import SwiftUI

/// Asks for the 4-digit code the companion shows over the video in mpv.
struct PairingView: View {
    @Environment(RemoteController.self) private var remote
    @State private var code = ""
    @State private var attempts = 0
    @FocusState private var isFocused: Bool

    private let length = 4
    private static let contentID = "content"

    var body: some View {
        NavigationStack {
            // Scrolls rather than squeezing: above the keyboard on a small
            // iPhone there isn't room for it all, and the instructions were
            // cut off after a line ("Type the code that appears over the vi…").
            ScrollViewReader { scroller in
                ScrollView {
                    VStack(spacing: 28) {
                        Image(systemName: "laptopcomputer.and.iphone")
                            .font(.system(size: 56))
                            .foregroundStyle(.tint)
                            .symbolRenderingMode(.hierarchical)

                        VStack(spacing: 8) {
                            Text("Enter Pairing Code")
                                .font(.title2.bold())
                            Text("Type the code that appears over the video in mpv on \(remote.computer?.name ?? String(localized: "your computer", comment: "Fills in the computer's name in “Type the code that appears over the video in mpv on %@.” when it has none")).")
                                .multilineTextAlignment(.center)
                                .foregroundStyle(.secondary)
                        }

                        codeField
                            .modifier(Shake(animatableData: CGFloat(attempts)))

                        Text(remote.pairingFailed ? "That code didn't match. Try again." : " ")
                            .font(.footnote)
                            .foregroundStyle(.red)
                            .multilineTextAlignment(.center)
                    }
                    .padding(32)
                    .frame(maxWidth: .infinity)
                    .id(Self.contentID)
                }
                .scrollBounceBehavior(.basedOnSize)
                .scrollDismissesKeyboard(.never)
                // When it doesn't all fit, keep the boxes and the "didn't match"
                // line in sight above the keyboard; the explanation scrolls off
                // the top, where it can be scrolled back to.
                .onReceive(NotificationCenter.default.publisher(for: UIResponder.keyboardDidShowNotification)) { _ in
                    withAnimation { scroller.scrollTo(Self.contentID, anchor: .bottom) }
                }
                .onChange(of: remote.pairingFailed) { _, failed in
                    guard failed else { return }
                    withAnimation { scroller.scrollTo(Self.contentID, anchor: .bottom) }
                }
            }
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button("Cancel", role: .cancel) { remote.forgetComputer() }
                }
            }
        }
        .interactiveDismissDisabled()
        .onAppear { isFocused = true }
        .onChange(of: code) { _, newValue in
            let digits = String(newValue.filter(\.isNumber).prefix(length))
            if digits != newValue { code = digits }
            if digits.count == length { remote.pair(code: digits) }
        }
        .onChange(of: remote.pairingFailed) { _, failed in
            guard failed else { return }
            withAnimation(.default) { attempts += 1 }
            code = ""
        }
    }

    /// A real text field, invisible, under four boxes that show its digits.
    private var codeField: some View {
        ZStack {
            TextField("", text: $code)
                .keyboardType(.numberPad)
                .textContentType(.oneTimeCode)
                .focused($isFocused)
                .foregroundStyle(.clear)
                .tint(.clear)
            HStack(spacing: 12) {
                ForEach(0..<length, id: \.self) { index in
                    let digit = index < code.count ? String(Array(code)[index]) : ""
                    Text(digit)
                        .font(.system(size: 34, weight: .semibold, design: .rounded))
                        .frame(width: 58, height: 70)
                        .background(.fill.tertiary, in: .rect(cornerRadius: 14))
                        .overlay {
                            RoundedRectangle(cornerRadius: 14)
                                .strokeBorder(index == code.count && isFocused ? Color.accentColor : .clear, lineWidth: 2)
                        }
                }
            }
            .allowsHitTesting(false)
        }
        .frame(height: 70)
        .contentShape(.rect)
        .onTapGesture { isFocused = true }
    }
}

private struct Shake: GeometryEffect {
    var animatableData: CGFloat

    func effectValue(size: CGSize) -> ProjectionTransform {
        ProjectionTransform(CGAffineTransform(translationX: 10 * sin(animatableData * .pi * 4), y: 0))
    }
}
