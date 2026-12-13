import SwiftUI
import UIKit

enum ClipTheme {
    static let accent = Color(UIColor { trait in
        trait.userInterfaceStyle == .dark ? UIColor(red: 0.37, green: 0.92, blue: 0.83, alpha: 1) : UIColor(red: 0.06, green: 0.46, blue: 0.43, alpha: 1)
    })
    static let background = Color(UIColor.systemGroupedBackground)
    static let surface = Color(UIColor.secondarySystemGroupedBackground)
    static let onAccent = Color(UIColor { trait in
        trait.userInterfaceStyle == .dark ? UIColor(red: 11.0 / 255, green: 18.0 / 255, blue: 32.0 / 255, alpha: 1) : .white
    })
}

// Test fixtures are compiled out of the installable Release IPA.
enum PreviewMode {
    static var enabled: Bool {
        #if DEBUG
        return CommandLine.arguments.contains("--ui-preview")
        #else
        return false
        #endif
    }
}
@main
struct MrALWClipApp: App {
    @StateObject private var model = ClipModel()
    @Environment(\.scenePhase) private var phase
    var body: some Scene {
        WindowGroup {
            ContentView(model: model)
                .modifier(PreviewAccessibility())
                .preferredColorScheme(PreviewMode.enabled ? nil : model.colorScheme)
                .environment(\.layoutDirection, .rightToLeft)
                .tint(ClipTheme.accent)
                .onAppear {
                    if PreviewMode.enabled { model.loadPreview() }
                    else { model.setActive(phase == .active) }
                }
                .onChange(of: phase) { value in if !PreviewMode.enabled { model.setActive(value == .active) } }
                .modifier(PrivacyCover())
        }
    }
}
struct PrivacyCover: ViewModifier {
    @Environment(\.scenePhase) private var phase
    func body(content: Content) -> some View {
        content.overlay {
            if phase != .active {
                ClipTheme.background.ignoresSafeArea().overlay {
                    Label("MrALW Clip", systemImage: "doc.on.clipboard").font(.title.bold())
                }.accessibilityHidden(true).transaction { $0.disablesAnimations = true }
            }
        }
    }
}
private struct ClipMotionKey: EnvironmentKey { static let defaultValue = false }
private struct ClipSolidSurfaceKey: EnvironmentKey { static let defaultValue = false }
extension EnvironmentValues {
    var clipReduceMotion: Bool {
        get { self[ClipMotionKey.self] }
        set { self[ClipMotionKey.self] = newValue }
    }
    var clipSolidSurfaces: Bool {
        get { self[ClipSolidSurfaceKey.self] }
        set { self[ClipSolidSurfaceKey.self] = newValue }
    }
}
struct PreviewAccessibility: ViewModifier {
    @Environment(\.dynamicTypeSize) private var size
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Environment(\.accessibilityReduceTransparency) private var reduceTransparency
    @Environment(\.colorSchemeContrast) private var contrast
    func body(content: Content) -> some View {
        content
            .environment(\.dynamicTypeSize, PreviewMode.enabled && CommandLine.arguments.contains("--ui-large") ? .accessibility5 : size)
            .environment(\.clipLegacyControls, PreviewMode.enabled && CommandLine.arguments.contains("--ui-legacy"))
            .environment(\.clipReduceMotion, reduceMotion || (PreviewMode.enabled && CommandLine.arguments.contains("--ui-reduced")))
            .environment(\.clipSolidSurfaces, reduceTransparency || contrast == .increased || (PreviewMode.enabled && CommandLine.arguments.contains("--ui-reduced")))
    }
}
private struct ImageReference: Identifiable { let id: String }
private enum ImageSheet: Identifiable {
    case share(String), edit(String), text(String)
    var imageID: String { switch self { case .share(let id), .edit(let id), .text(let id): return id } }
    var id: String { switch self { case .share: return "share-" + imageID; case .edit: return "edit-" + imageID; case .text: return "text-" + imageID } }
}
struct ContentView: View {
    @ObservedObject var model: ClipModel
    @Environment(\.dynamicTypeSize) private var typeSize
    @Environment(\.verticalSizeClass) private var verticalSize
    @State private var tab = PreviewMode.enabled && CommandLine.arguments.contains("--ui-settings") ? 1 : 0
    @State private var scanner = false
    @State private var pending: Pairing?
    @State private var confirmPair = false
    @State private var errorText = ""
    @State private var showError = false
    @State private var zoom: ImageReference?
    @State private var sheet: ImageSheet?
    @State private var confirmForget = false
    @State private var confirmClear = false
    var body: some View {
        TabView(selection: $tab) {
            NavigationStack { receiveScreen }
                .tabItem { Label("الصور", systemImage: "photo.on.rectangle") }.tag(0)
            NavigationStack { settingsScreen }
                .tabItem { Label("الإعدادات", systemImage: "slider.horizontal.3") }.tag(1)
        }
        .sheet(isPresented: $scanner, onDismiss: {
            if pending != nil { confirmPair = true }
            else if !errorText.isEmpty { showError = true }
        }) {
            NavigationStack {
                QRScanner { text in
                    do { pending = try Pairing.parse(text); errorText = "" }
                    catch { pending = nil; errorText = "هذا ليس رمز ربط صالحًا لـ MrALW Clip" }
                    scanner = false
                }.ignoresSafeArea(edges: .bottom)
                    .navigationTitle("ربط الكمبيوتر")
                    .toolbar { Button("إغلاق") { scanner = false }.frame(minHeight: 44) }
            }.modifier(PrivacyCover())
        }
        .alert("تأكيد الكمبيوتر", isPresented: $confirmPair) {
            Button("ربط") { if let value = pending { model.pair(value) } }
            Button("إلغاء", role: .cancel) { pending = nil }
        } message: {
            Text("العنوان: \(pending?.host ?? "")\nالبصمة: \(String((pending?.pin ?? "").prefix(16)))\nقارنها ببصمة برنامج الكمبيوتر.")
        }
        .alert("تعذّر الربط", isPresented: $showError) { Button("حسنًا", role: .cancel) {} } message: { Text(errorText) }
        .confirmationDialog("حذف الربط من الهاتف؟", isPresented: $confirmForget, titleVisibility: .visible) {
            Button("حذف الربط", role: .destructive) { model.forget() }
        } message: { Text("لإلغاء صلاحية الرمز نفسه، استخدم إلغاء الربط من الكمبيوتر.") }
        .confirmationDialog("مسح الصور المؤقتة من الهاتف؟", isPresented: $confirmClear, titleVisibility: .visible) {
            Button("مسح الصور", role: .destructive) { model.clear(); model.status = "مُسحت صور الهاتف؛ الصور الباقية في الكمبيوتر تعود عند إعادة الاتصال" }
        }
        .fullScreenCover(item: $zoom, onDismiss: { model.interactionID = nil }) { reference in
            NavigationStack {
                if let item = model.items.first(where: { $0.id == reference.id }) {
                    ZoomImage(data: item.data, id: item.id)
                        .navigationTitle("معاينة الصورة").navigationBarTitleDisplayMode(.inline)
                        .toolbar { Button("إغلاق") { zoom = nil }.frame(minHeight: 44).accessibilityIdentifier("closeZoom").keyboardShortcut(.cancelAction) }
                }
            }.modifier(PrivacyCover())
        }
        .sheet(item: $sheet, onDismiss: { model.interactionID = nil; model.cancelText() }) { destination in
            Group {
            if let item = model.items.first(where: { $0.id == destination.imageID }), let image = UIImage(data: item.data) {
                switch destination {
                case .share: ShareImage(image: image)
                case .edit:
                    ImageEditor(image: image) { result in
                        guard model.replaceImage(result, id: item.id) else { return model.status }
                        sheet = nil; return nil
                    }
                case .text: RecognizedTextScreen(model: model)
                }
            } else { Text("انتهت صلاحية الصورة").padding() }
            }.modifier(PrivacyCover())
        }
        .onChange(of: model.items.map(\.id)) { ids in
            if let value = zoom, !ids.contains(value.id) { zoom = nil }
            if let value = sheet, !ids.contains(value.imageID) { sheet = nil }
        }
    }
    private var receiveScreen: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: compactLandscape ? 12 : 20) {
                connectionStatus
                if let item = model.selected {
                    imageCard(item)
                    if model.items.count > 1 { history }
                } else { emptyState }
                Label("صور مؤقتة؛ تُمسح معاينات الهاتف عند مغادرة التطبيق.", systemImage: "lock")
                    .font(.footnote).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
            }.padding(.horizontal, 20).padding(.vertical, compactLandscape ? 12 : 20).frame(maxWidth: 680).frame(maxWidth: .infinity)
        }.accessibilityIdentifier("receiveScroll").background(ClipTheme.background)
            .clipBottomBar {
                if let item = model.selected {
                    receiveDock(item)
                }
            }
            .navigationTitle("MrALW Clip").navigationBarTitleDisplayMode(.inline)
            .toolbar {
                if model.pairing != nil {
                    Button { model.toggleReceiving() } label: {
                        Label(model.receiving ? "إيقاف الاستقبال" : "استئناف الاستقبال", systemImage: model.receiving ? "pause.circle" : "play.circle")
                    }.labelStyle(.iconOnly).frame(minWidth: 44, minHeight: 44)
                }
            }
    }
    private var compactLandscape: Bool { verticalSize == .compact && !typeSize.isAccessibilitySize }
    private func copyButton(_ item: ClipItem) -> some View {
        Button { model.copyImage(id: item.id) } label: {
                            Label(model.copiedID == item.id ? "تم النسخ" : typeSize.isAccessibilitySize ? "نسخ" : "نسخ الصورة", systemImage: model.copiedID == item.id ? "checkmark" : "doc.on.doc")
                                .frame(maxWidth: .infinity, minHeight: 48)
                        }.clipPrimaryAction().accessibilityIdentifier("copyImage")
                            .accessibilityLabel(model.copiedID == item.id ? "تم النسخ" : "نسخ الصورة")
                            .accessibilityHint("الصورة جاهزة للصق في تطبيق آخر")
                            .keyboardShortcut("c", modifiers: .command)
    }
    private func receiveDock(_ item: ClipItem) -> some View {
        ClipControlGroup {
            if compactLandscape {
                HStack(spacing: 12) { actions(item); copyButton(item) }
            } else {
                VStack(spacing: 12) {
                    if !typeSize.isAccessibilitySize { HStack(spacing: 12) { actions(item) } }
                    copyButton(item)
                }
            }
        }
        .padding(.horizontal, 20).padding(.vertical, 12)
        .frame(maxWidth: 680).frame(maxWidth: .infinity)
        .background(DockSurface())
    }
    private var connectionLabel: some View {
        Label(model.connected ? (typeSize.isAccessibilitySize || compactLandscape ? "متصل" : "متصل بالكمبيوتر") : model.receiving ? "بانتظار الاتصال" : "الاستقبال متوقف",
              systemImage: model.connected ? "checkmark.shield" : "wifi.slash")
            .font(.subheadline.weight(.semibold))
    }
    private var statusText: some View {
        Text(model.status).font(.footnote).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
    }
    private var connectionStatus: some View {
        Group {
            if compactLandscape {
                HStack(alignment: .firstTextBaseline, spacing: 12) { connectionLabel; Spacer(minLength: 8); statusText }
            } else {
                VStack(alignment: .leading, spacing: 6) { connectionLabel; statusText }
            }
        }.accessibilityElement(children: .combine).accessibilityIdentifier("connectionStatus")
    }
    private func imageCard(_ item: ClipItem) -> some View {
        VStack(alignment: .leading, spacing: 16) {
            Button {
                model.interactionID = item.id; zoom = ImageReference(id: item.id)
            } label: {
                Image(uiImage: item.thumbnail).resizable().scaledToFit().frame(maxWidth: .infinity, maxHeight: compactLandscape ? 120 : 220)
                    .clipShape(RoundedRectangle(cornerRadius: 12))
                    .overlay(alignment: .bottomTrailing) {
                        Image(systemName: "arrow.up.left.and.arrow.down.right")
                            .font(.body.weight(.semibold)).padding(10)
                            .background(ClipTheme.surface, in: Circle()).padding(8)
                    }
            }.buttonStyle(.plain).accessibilityLabel("تكبير الصورة المحددة")
                .accessibilityHint("افتح الصورة للتكبير بإصبعين أو بالنقر مرتين")
                .accessibilityIdentifier("openZoom")
            ViewThatFits(in: .horizontal) {
                HStack { lifetime; Spacer(); imageBadge(item) }
                VStack(alignment: .leading, spacing: 8) { lifetime; imageBadge(item) }
            }.font(.footnote).foregroundStyle(.secondary)
            if typeSize.isAccessibilitySize {
                VStack(spacing: 8) { actions(item) }
            }
        }.clipCard()
    }
    private var lifetime: some View {
        Label("متبقي \u{2066}\(model.remaining / 60):\(String(format: "%02d", model.remaining % 60))\u{2069}", systemImage: "timer")
            .accessibilityLabel("تنتهي الصورة بعد \(model.remaining / 60) دقيقة و\(model.remaining % 60) ثانية")
    }
    @ViewBuilder private func imageBadge(_ item: ClipItem) -> some View {
        if item.edited { Label("معدّلة", systemImage: "pencil.circle").accessibilityIdentifier("editedBadge") }
        else { Text("نسخة الهاتف") }
    }
    private func actions(_ item: ClipItem) -> some View {
        Group {
            action("مشاركة", icon: "square.and.arrow.up", id: "shareImage") { present(.share(item.id)) }
            action("تعديل", icon: "crop", id: "editImage") { present(.edit(item.id)) }
            action("النص", icon: "text.viewfinder", id: "extractText") { present(.text(item.id)); model.extractText() }
                .accessibilityLabel("استخراج النص من الصورة")
        }
    }
    private func action(_ title: String, icon: String, id: String, perform: @escaping () -> Void) -> some View {
        Button(action: perform) {
            if typeSize.isAccessibilitySize || compactLandscape {
                Label(title, systemImage: icon).frame(maxWidth: .infinity, minHeight: 44)
            } else {
                VStack(spacing: 5) { Image(systemName: icon).font(.title3); Text(title).font(.subheadline) }
                    .frame(maxWidth: .infinity, minHeight: 52)
            }
        }.clipSecondaryAction(floating: !typeSize.isAccessibilitySize).accessibilityIdentifier(id)
    }
    private var history: some View {
        VStack(alignment: .leading, spacing: 10) {
            HStack { Text("الصور المؤقتة").font(.headline); Spacer(); Text("\(model.items.count)").font(.subheadline.monospacedDigit()).foregroundStyle(.secondary) }
            ScrollView(.horizontal, showsIndicators: false) {
                HStack(spacing: 12) {
                    ForEach(Array(model.items.enumerated()), id: \.element.id) { index, item in
                        Button { model.select(item.id) } label: {
                            Image(uiImage: item.thumbnail).resizable().scaledToFit().frame(width: 96, height: 68)
                                .padding(8).background(ClipTheme.surface, in: RoundedRectangle(cornerRadius: 12))
                                .overlay(RoundedRectangle(cornerRadius: 12).stroke(item.id == model.selectedID ? ClipTheme.accent : Color.secondary, lineWidth: item.id == model.selectedID ? 2 : 1))
                                .overlay(alignment: .bottomTrailing) {
                                    if item.id == model.selectedID {
                                        Image(systemName: "checkmark.circle.fill").foregroundStyle(ClipTheme.onAccent, ClipTheme.accent)
                                            .padding(4).background(ClipTheme.surface, in: Circle()).padding(4)
                                    }
                                }
                        }.buttonStyle(.plain).accessibilityLabel("الصورة \(index + 1)")
                            .accessibilityValue(item.edited ? "معدّلة" : "الأصلية")
                            .accessibilityAddTraits(item.id == model.selectedID ? .isSelected : [])
                            .accessibilityIdentifier("history-\(index)")
                    }
                }.padding(3)
            }
        }
    }
    private var emptyState: some View {
        VStack(spacing: 16) {
            Image(systemName: "photo.badge.plus").font(.system(size: 44)).foregroundStyle(ClipTheme.accent).accessibilityHidden(true)
            Text("من شاشتك، إلى حافظة هاتفك").font(.title2.bold())
            Text("التقط بـ Win + Shift + S، ثم افتح هذه الشاشة لاستقبال الصورة.")
                .font(.body).foregroundStyle(.secondary)
            if model.pairing == nil {
                Button { beginScan() } label: { Label("ربط الكمبيوتر", systemImage: "qrcode.viewfinder").frame(maxWidth: .infinity, minHeight: 48) }
                    .clipPrimaryAction()
            }
        }.multilineTextAlignment(.center).padding(.vertical, 24).clipCard()
    }
    private var settingsScreen: some View {
        Form {
            Section("الاستقبال") {
                Toggle("نسخ تلقائي أثناء فتح التطبيق", isOn: $model.autoCopy)
                Text("عند تفعيله، تستبدل الصورة الجديدة محتوى الحافظة. الاستقبال يعمل أثناء فتح التطبيق.")
                    .font(.footnote).foregroundStyle(.secondary)
                Toggle("اهتزاز عند اكتمال النسخ", isOn: $model.haptics)
                Picker("المظهر", selection: $model.theme) {
                    Text("حسب النظام").tag("system"); Text("داكن").tag("dark"); Text("فاتح").tag("light")
                }
            }
            Section("الكمبيوتر المرتبط") {
                if let pair = model.pairing {
                    LabeledContent("العنوان", value: pair.host).monospacedDigit()
                    DisclosureGroup("بصمة الكمبيوتر") { Text(pair.pin).font(.caption.monospaced()).textSelection(.enabled).environment(\.layoutDirection, .leftToRight) }
                    Button("إعادة الاتصال") { model.receiving = true; model.connect() }.frame(minHeight: 44)
                }
                Button { beginScan() } label: { Label(model.pairing == nil ? "ربط الكمبيوتر" : "ربط كمبيوتر آخر", systemImage: "qrcode.viewfinder") }.frame(minHeight: 44)
                if model.pairing != nil { Button("حذف الربط", role: .destructive) { confirmForget = true }.frame(minHeight: 44) }
            }
            Section("الخصوصية") {
                Label("لا يُحفظ شيء تلقائيًا في المعرض", systemImage: "photo")
                Label("النقل محلي ومشفّر", systemImage: "lock.shield")
                Button("مسح الصور المؤقتة من الهاتف", role: .destructive) { confirmClear = true }.frame(minHeight: 44).disabled(model.items.isEmpty)
            }
            Section("المساعدة والتحديثات") {
                Text("إذا لم يتصل: تحقق من نفس الشبكة وصلاحية Local Network، ثم افحص حالة الاتصال من برنامج الكمبيوتر.")
                Text("المعاينة: كبّر بإصبعين، أو انقر مرتين. المحرر: حرّك التحديد واسحب مقبضه، أو استخدم أدوات الضبط الدقيق.")
                Link("صفحة تنزيل النسخ الجديدة", destination: URL(string: "https://github.com/alwaleedalharti/MrALW-Clips-Public/releases")!).frame(minHeight: 44)
                Text("الإصدار 0.2.2 • التحديث عبر IPA وKsign").font(.footnote).foregroundStyle(.secondary)
            }
        }.navigationTitle("الإعدادات").navigationBarTitleDisplayMode(.inline)
    }
    private func present(_ value: ImageSheet) { model.interactionID = value.imageID; sheet = value }
    private func beginScan() { pending = nil; errorText = ""; scanner = true }
}

struct RecognizedTextScreen: View {
    @ObservedObject var model: ClipModel
    @Environment(\.dismiss) private var dismiss
    @State private var draft = ""
    @State private var copied = false
    var body: some View {
        NavigationStack {
            Group {
                if model.recognizing {
                    VStack(spacing: 16) {
                        ProgressView("جاري استخراج النص على الهاتف…")
                        Button("إلغاء الاستخراج") { model.cancelText(); dismiss() }.frame(minHeight: 44)
                    }.frame(maxWidth: .infinity, maxHeight: .infinity)
                } else if model.recognizedText.isEmpty {
                    VStack(spacing: 16) {
                        Image(systemName: "text.magnifyingglass").font(.largeTitle).accessibilityHidden(true)
                        Text(model.status).multilineTextAlignment(.center)
                        Button("حاول مرة أخرى") { model.extractText() }.frame(minHeight: 44)
                    }.padding().frame(maxWidth: .infinity, maxHeight: .infinity)
                } else {
                    VStack(alignment: .leading, spacing: 12) {
                        Text("راجع النص وعدّله قبل نسخه.").font(.subheadline)
                        Text(model.textLanguages).font(.footnote).foregroundStyle(.secondary)
                        TextEditor(text: $draft).font(.body).accessibilityLabel("النص المستخرج القابل للتعديل")
                            .accessibilityIdentifier("recognizedTextEditor")
                            .onChange(of: draft) { _ in copied = false }
                    }.padding(20)
                }
            }.background(ClipTheme.background)
                .clipBottomBar {
                    if !model.recognizing && !model.recognizedText.isEmpty {
                        Button { copied = model.copyText(draft) } label: { Label(copied ? "تم النسخ" : "نسخ النص", systemImage: copied ? "checkmark" : "doc.on.doc").frame(maxWidth: .infinity, minHeight: 48) }
                            .clipPrimaryAction().disabled(draft.isEmpty || model.remaining <= 0)
                            .padding(20).background(DockSurface())
                    }
                }
                .navigationTitle("النص المستخرج").navigationBarTitleDisplayMode(.inline)
                .toolbar { Button("إغلاق") { model.cancelText(); dismiss() }.frame(minHeight: 44).keyboardShortcut(.cancelAction) }
                .onAppear { draft = model.recognizedText }
                .onChange(of: model.recognizedText) { draft = $0; copied = false }
        }.presentationDragIndicator(.visible)
    }
}
struct ClipPrimaryButton: ButtonStyle {
    @Environment(\.clipReduceMotion) private var reduceMotion
    @Environment(\.isEnabled) private var enabled
    func makeBody(configuration: Configuration) -> some View {
        configuration.label.font(.headline).foregroundStyle(ClipTheme.onAccent)
            .padding(.horizontal, 16).padding(.vertical, 4)
            .background {
                RoundedRectangle(cornerRadius: 14).fill(ClipTheme.accent)
                    .overlay { RoundedRectangle(cornerRadius: 14).fill(Color.black.opacity(configuration.isPressed ? 0.08 : 0)) }
            }
            .opacity(enabled ? 1 : 0.45)
            .scaleEffect(configuration.isPressed && !reduceMotion ? 0.98 : 1)
            .animation(reduceMotion ? nil : .interactiveSpring(response: 0.3, dampingFraction: 1), value: configuration.isPressed)
            .contentShape(RoundedRectangle(cornerRadius: 14))
    }
}
struct DockSurface: View {
    @Environment(\.clipSolidSurfaces) private var solid
    @Environment(\.clipLegacyControls) private var legacy
    var body: some View {
        if #available(iOS 26.0, *), !solid && !legacy {
            Color.clear
        } else {
            Group {
                if solid { ClipTheme.surface }
                else { Rectangle().fill(.regularMaterial) }
            }.overlay(alignment: .top) { Divider() }
        }
    }
}
struct ClipCard: ViewModifier {
    func body(content: Content) -> some View {
        content.frame(maxWidth: .infinity, alignment: .leading).padding(16)
            .background(ClipTheme.surface, in: RoundedRectangle(cornerRadius: 20))
    }
}
extension View { func clipCard() -> some View { modifier(ClipCard()) } }
struct ShareImage: UIViewControllerRepresentable {
    let image: UIImage
    func makeUIViewController(context: Context) -> UIActivityViewController {
        let controller = UIActivityViewController(activityItems: [image], applicationActivities: nil)
        controller.excludedActivityTypes = [.saveToCameraRoll]
        return controller
    }
    func updateUIViewController(_ uiViewController: UIActivityViewController, context: Context) {}
}
