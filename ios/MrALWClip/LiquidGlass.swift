import SwiftUI

// Availability stays at the presentation boundary: transport and image content
// are unchanged, and the Release app still supports iOS 16 and later.
private struct ClipLegacyControlsKey: EnvironmentKey { static let defaultValue = false }
extension EnvironmentValues {
    var clipLegacyControls: Bool {
        get { self[ClipLegacyControlsKey.self] }
        set { self[ClipLegacyControlsKey.self] = newValue }
    }
}

struct ClipPrimaryAction: ViewModifier {
    @Environment(\.clipSolidSurfaces) private var solid
    @Environment(\.clipLegacyControls) private var legacy
    func body(content: Content) -> some View {
        if #available(iOS 26.0, *), !solid && !legacy {
            content.font(.headline).foregroundStyle(ClipTheme.onAccent).buttonStyle(.glassProminent)
                .buttonBorderShape(.capsule).tint(ClipTheme.accent)
        } else {
            content.buttonStyle(ClipPrimaryButton())
        }
    }
}

struct ClipSecondaryAction: ViewModifier {
    var floating = true
    @Environment(\.clipSolidSurfaces) private var solid
    @Environment(\.clipLegacyControls) private var legacy
    func body(content: Content) -> some View {
        if #available(iOS 26.0, *), floating && !solid && !legacy {
            content.buttonStyle(.glass).buttonBorderShape(.capsule).tint(.primary)
        } else {
            content.buttonStyle(.bordered)
        }
    }
}

struct ClipControlGroup<Controls: View>: View {
    @Environment(\.clipSolidSurfaces) private var solid
    @Environment(\.clipLegacyControls) private var legacy
    let controls: Controls
    init(@ViewBuilder content: () -> Controls) { controls = content() }
    var body: some View {
        if #available(iOS 26.0, *), !solid && !legacy {
            // Nearby controls share one renderer, without a second glass panel.
            GlassEffectContainer(spacing: 8) { controls }
        } else { controls }
    }
}

struct ClipBottomBar<Bar: View>: ViewModifier {
    @Environment(\.clipSolidSurfaces) private var solid
    @Environment(\.clipLegacyControls) private var legacy
    let bar: Bar
    var extendsScrollEdge: Bool
    func body(content: Content) -> some View {
        if #available(iOS 26.0, *), extendsScrollEdge && !solid && !legacy {
            // Let the system extend the scroll edge effect up to the controls.
            content.safeAreaBar(edge: .bottom, spacing: 0) { bar }
        } else {
            // Safe-area insets can leave the scroll view's hit-test frame
            // behind the controls. Separate layout regions also keep native
            // swipe gestures and history selection out of the dock.
            VStack(spacing: 0) {
                content.frame(maxWidth: .infinity, maxHeight: .infinity).clipped()
                bar.fixedSize(horizontal: false, vertical: true)
            }.background(ClipTheme.background)
        }
    }
}

extension View {
    func clipPrimaryAction() -> some View { modifier(ClipPrimaryAction()) }
    func clipSecondaryAction(floating: Bool = true) -> some View { modifier(ClipSecondaryAction(floating: floating)) }
    func clipBottomBar<Bar: View>(extendsScrollEdge: Bool = false, @ViewBuilder content: () -> Bar) -> some View {
        modifier(ClipBottomBar(bar: content(), extendsScrollEdge: extendsScrollEdge))
    }
}
