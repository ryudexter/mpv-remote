import Foundation
import Network
import Observation
import RemoteProtocol
import UIKit

/// The app's one connection to a companion: pairing, the live player state,
/// sending commands, and the Watch app's relay.
@Observable
final class RemoteController {
    enum Status: Equatable {
        case connecting
        case needsPairing
        case connected
        /// The last attempt failed; another one is scheduled.
        case unreachable
    }

    private(set) var computer: SavedComputer?
    private(set) var status = Status.connecting
    /// Goes up each time the computer has just accepted the connection (or the
    /// demo has started), for the tick at the top of the screen (ConnectedTick):
    /// on opening the app or coming back to it, after pairing, and when a lost
    /// connection comes back.
    private(set) var connectedMoments = 0
    private(set) var state = PlayerState()
    /// Set when the last pairing code was wrong, cleared on the next attempt.
    private(set) var pairingFailed = false
    /// The frame mpv is showing, from companions that send one.
    private(set) var thumbnail: UIImage?

    /// Set while the built-in demo stands in for a real computer.
    private var demo: DemoPlayer?
    var isDemo: Bool { demo != nil }

    /// When `state` arrived, so playback position can be extrapolated between updates.
    private var stateReceivedAt = Date.now
    private var connection: NWConnection?
    private var retryTask: Task<Void, Never>?
    private var timeoutTask: Task<Void, Never>?
    /// Runs from `hello` until the companion answers it.
    private var handshakeTask: Task<Void, Never>?
    private var isActive = true

    private var relay: WatchRelay?
    /// Runs while the Watch app is in use, which keeps the connection open with
    /// this app in the background.
    private var watchTimeout: Task<Void, Never>?
    private var watchBackgroundTask = UIBackgroundTaskIdentifier.invalid
    /// Commands from the Watch that arrived before the companion had accepted
    /// the connection, usually because the first one woke this app.
    private var watchCommandsWaiting: [PlayerCommand] = []

    init() {
        computer = SavedComputer.load()
        if computer != nil { connect() }
        // Here rather than in a view: the Watch can start this app in the
        // background, with no views.
        relay = WatchRelay { [weak self] message in self?.handle(message) }
        relay?.activate()
        pushToWatchOnChange()
    }

    /// Where playback is at `date`, assuming it carried on since the last update.
    func position(at date: Date) -> Double {
        guard let position = state.position else { return 0 }
        guard !state.isPaused else { return position }
        let extrapolated = position + date.timeIntervalSince(stateReceivedAt) * state.speed
        return min(extrapolated, state.duration ?? extrapolated)
    }

    // MARK: Choosing a computer

    func choose(_ computer: SavedComputer) {
        var computer = computer
        // Paired with it before? Then there's no code to enter.
        computer.token = computer.token ?? SavedComputer.token(for: computer.name)
        self.computer = computer
        computer.save()
        connect()
    }

    /// Plays with the pretend player instead of a computer. Not saved, so the
    /// next launch starts at the computer list again.
    func startDemo() {
        disconnect()
        let demo = DemoPlayer()
        demo.onChange = { [weak self] state in self?.receive(state) }
        self.demo = demo
        computer = SavedComputer(name: String(localized: "Demo Mac", comment: "The pretend computer's name in Demo Mode"), address: .demo, token: "demo")
        status = .connected
        connectedMoments += 1
        receive(demo.state)
    }

    func forgetComputer() {
        disconnect()
        demo = nil
        SavedComputer.forget()
        computer = nil
        status = .connecting
        state = PlayerState()
        thumbnail = nil
        pairingFailed = false
        watchCommandsWaiting = []
    }

    func pair(code: String) {
        pairingFailed = false
        send(.pair(code: code, deviceName: UIDevice.current.name, deviceID: SavedComputer.deviceID))
    }

    // MARK: App lifecycle

    /// iOS suspends the app soon after it leaves the screen, so the connection
    /// is dropped on purpose there and made again on return.
    func setActive(_ active: Bool) {
        guard active != isActive else { return }
        isActive = active
        if active {
            // The Watch may have kept the connection open meanwhile.
            if connection == nil { connect() }
        } else if watchTimeout == nil {
            disconnect()
        }
    }

    // MARK: Commands

    func send(_ command: PlayerCommand) {
        if let demo {
            demo.perform(command)
            return
        }
        // Sent before the companion has accepted the token, a command gets
        // "pairing required" back, which would throw a good token away.
        guard status == .connected else { return }
        applyOptimistically(command)
        send(.command(command))
    }

    /// Shows the effect of a command right away instead of after the round
    /// trip; the companion's next update confirms or corrects it.
    private func applyOptimistically(_ command: PlayerCommand) {
        let now = Date.now
        switch command {
        case .togglePause:
            reanchorPosition(to: position(at: now))
            state.isPaused.toggle()
        case .seek(let seconds):
            reanchorPosition(to: seconds)
        case .skip(let seconds):
            reanchorPosition(to: min(max(0, position(at: now) + seconds), state.duration ?? .infinity))
        case .setVolume(let volume):
            state.volume = volume
        case .toggleMute:
            state.isMuted.toggle()
        case .setSpeed(let speed):
            reanchorPosition(to: position(at: now))
            state.speed = speed
        case .selectAudio(let id):
            select(id, kind: .audio)
        case .selectSubtitle(let id):
            select(id, kind: .subtitle)
        default:
            break
        }
    }

    private func reanchorPosition(to seconds: Double) {
        state.position = seconds
        stateReceivedAt = .now
    }

    private func select(_ id: Int?, kind: Track.Kind) {
        for index in state.tracks.indices where state.tracks[index].kind == kind {
            state.tracks[index].isSelected = state.tracks[index].number == id
        }
    }

    // MARK: Connection

    func connect() {
        guard computer?.endpoint != nil else { return }
        if status != .needsPairing { status = .connecting }
        openConnection()
    }

    /// Like `connect()`, but leaves `status` alone, so retrying after a lost
    /// connection keeps saying so instead of flicking back to "Connecting…".
    private func openConnection() {
        guard let computer, let endpoint = computer.endpoint else { return }
        disconnect()

        let parameters = NWParameters.tcp
        let websocket = NWProtocolWebSocket.Options()
        websocket.autoReplyPing = true
        parameters.defaultProtocolStack.applicationProtocols.insert(websocket, at: 0)

        let connection = NWConnection(to: endpoint, using: parameters)
        connection.stateUpdateHandler = { [weak self] newState in
            MainActor.assumeIsolated { self?.connection(connection, changedTo: newState) }
        }
        self.connection = connection
        connection.start(queue: .main)
        receive(on: connection)

        // A Bonjour name that has gone away, as it does whenever mpv quits,
        // doesn't fail the connection: it just waits for the name to come back.
        timeoutTask = Task { [weak self] in
            try? await Task.sleep(for: .seconds(5))
            guard !Task.isCancelled, let self, connection === self.connection, connection.state != .ready else { return }
            self.connectionLost()
        }
    }

    private func disconnect() {
        retryTask?.cancel()
        retryTask = nil
        timeoutTask?.cancel()
        timeoutTask = nil
        handshakeTask?.cancel()
        handshakeTask = nil
        connection?.cancel()
        connection = nil
    }

    private func connection(_ connection: NWConnection, changedTo newState: NWConnection.State) {
        guard connection === self.connection else { return }
        switch newState {
        case .ready:
            send(.hello(version: RemoteService.protocolVersion, token: computer?.token))
            // Something is listening, but not necessarily the companion, or not
            // answering: without this the screen would say "Connecting" for ever.
            handshakeTask = Task { [weak self] in
                try? await Task.sleep(for: .seconds(10))
                guard !Task.isCancelled, let self, connection === self.connection else { return }
                self.connectionLost()
            }
        case .waiting, .failed:
            connectionLost()
        default:
            break
        }
    }

    private func connectionLost() {
        disconnect()
        if status != .needsPairing { status = .unreachable }
        // Whatever was playing may have stopped since; don't keep showing it.
        state = PlayerState()
        thumbnail = nil
        watchCommandsWaiting = []
        guard isActive || watchTimeout != nil else { return }
        retryTask = Task { [weak self] in
            try? await Task.sleep(for: .seconds(2))
            guard !Task.isCancelled else { return }
            self?.openConnection()
        }
    }

    private func receive(on connection: NWConnection) {
        connection.receiveMessage { [weak self] data, context, _, error in
            MainActor.assumeIsolated {
                guard let self, connection === self.connection else { return }
                if error != nil || context?.isFinal == true {
                    self.connectionLost()
                    return
                }
                if let data, let message = try? JSONDecoder().decode(ServerMessage.self, from: data) {
                    self.handle(message)
                }
                self.receive(on: connection)
            }
        }
    }

    private func handle(_ message: ServerMessage) {
        switch message {
        case .welcome(let computerName):
            handshakeTask?.cancel()
            if status != .connected { connectedMoments += 1 }
            status = .connected
            if computer?.name != computerName {
                computer?.name = computerName
                computer?.save()
            }
            for command in watchCommandsWaiting { send(command) }
            watchCommandsWaiting = []
        case .pairingRequired:
            handshakeTask?.cancel()
            // The companion doesn't know this phone, or no longer does.
            if let token = computer?.token { SavedComputer.forgetToken(token) }
            if let name = computer?.name { SavedComputer.forgetToken(for: name) }
            computer?.token = nil
            status = .needsPairing
        case .paired(let token):
            computer?.token = token
            computer?.save()
        case .pairingFailed:
            pairingFailed = true
        case .state(let newState):
            receive(newState)
        case .thumbnail(let jpeg):
            thumbnail = jpeg.flatMap(UIImage.init(data:))
        }
    }

    private func receive(_ newState: PlayerState) {
        state = newState
        stateReceivedAt = .now
    }

    private func send(_ message: ClientMessage) {
        guard let connection, let data = try? JSONEncoder().encode(message) else { return }
        let metadata = NWProtocolWebSocket.Metadata(opcode: .text)
        let context = NWConnection.ContentContext(identifier: "message", metadata: [metadata])
        connection.send(content: data, contentContext: context, isComplete: true, completion: .idempotent)
    }

    // MARK: Apple Watch

    /// What the Watch app shows.
    private var watchState: WatchState {
        let connection: WatchState.Connection = switch (computer, status) {
        case (nil, _): .noComputer
        case (_, .connecting): .connecting
        case (_, .needsPairing): .needsPairing
        case (_, .connected): .connected
        case (_, .unreachable): .unreachable
        }
        let now = Date.now
        var player = state
        player.position = state.position.map { _ in position(at: now) }
        player.playlist = []
        player.chapters = []
        player.tracks.removeAll { $0.kind == .video }
        return WatchState(computerName: computer?.name, connection: connection, player: player,
                          playlistCount: state.playlist.count, positionDate: now)
    }

    /// Sends the Watch each change, whether or not this app is on screen.
    private func pushToWatchOnChange() {
        let watchState = withObservationTracking { self.watchState } onChange: { [weak self] in
            // Called before the change is made; the next turn sees it.
            Task { @MainActor in self?.pushToWatchOnChange() }
        }
        relay?.push(watchState)
    }

    private func handle(_ message: WatchMessage) -> WatchState? {
        watchIsInUse()
        switch message {
        case .command(let command):
            if status == .connected {
                send(command)
            } else if computer != nil {
                watchCommandsWaiting.append(command)
            }
        case .requestState, .state:
            break
        }
        return watchState
    }

    /// Stays connected for 25 seconds after each message from the Watch, even
    /// with this app in the background. While it's open, the Watch app checks in
    /// every 15 seconds, so the connection lasts as long as it does.
    private func watchIsInUse() {
        if watchBackgroundTask == .invalid {
            watchBackgroundTask = UIApplication.shared.beginBackgroundTask(withName: "Apple Watch") { [weak self] in
                self?.watchWentAway()
            }
        }
        watchTimeout?.cancel()
        watchTimeout = Task { [weak self] in
            try? await Task.sleep(for: .seconds(25))
            guard !Task.isCancelled else { return }
            self?.watchWentAway()
        }
        if connection == nil, demo == nil { connect() }
    }

    private func watchWentAway() {
        watchTimeout?.cancel()
        watchTimeout = nil
        // Started in the background for the Watch, the app never had a scene
        // to leave the screen, so `setActive(false)` was never called.
        if UIApplication.shared.applicationState == .background {
            isActive = false
            disconnect()
        }
        if watchBackgroundTask != .invalid {
            UIApplication.shared.endBackgroundTask(watchBackgroundTask)
            watchBackgroundTask = .invalid
        }
    }
}
