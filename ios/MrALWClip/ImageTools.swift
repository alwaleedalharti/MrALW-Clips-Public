import SwiftUI
import UIKit

final class ZoomControls: ObservableObject {
    enum Action { case larger, smaller, fit }
    @Published var scale: CGFloat = 1
    @Published var sequence = 0
    var action: Action = .fit
    func send(_ value: Action) { action = value; sequence += 1 }
}
struct ZoomImage: View {
    let data: Data
    let id: String
    @StateObject private var controls = ZoomControls()
    var body: some View {
        ZoomCanvas(data: data, id: id, controls: controls)
            .background(ClipTheme.background)
            .clipBottomBar(extendsScrollEdge: true) {
                ClipControlGroup { HStack(spacing: 12) {
                    Button { controls.send(.smaller) } label: { Image(systemName: "minus.magnifyingglass").frame(minWidth: 44, minHeight: 44) }
                        .accessibilityLabel("تصغير").accessibilityIdentifier("zoomOut").keyboardShortcut("-", modifiers: .command)
                    Button { controls.send(.fit) } label: { Text("\(Int(controls.scale * 100))٪").monospacedDigit().frame(minWidth: 64, minHeight: 44) }
                        .accessibilityLabel("إعادة الصورة لحجم الشاشة").accessibilityValue("\(Int(controls.scale * 100)) بالمئة")
                        .accessibilityIdentifier("zoomFit").keyboardShortcut("0", modifiers: .command)
                    Button { controls.send(.larger) } label: { Image(systemName: "plus.magnifyingglass").frame(minWidth: 44, minHeight: 44) }
                        .accessibilityLabel("تكبير").accessibilityIdentifier("zoomIn").keyboardShortcut("+", modifiers: .command)
                }.clipSecondaryAction() }.frame(maxWidth: .infinity).padding(12).background(DockSurface())
            }
    }
}
struct ZoomCanvas: UIViewRepresentable {
    let data: Data
    let id: String
    @ObservedObject var controls: ZoomControls
    @Environment(\.clipReduceMotion) private var reduceMotion
    func makeCoordinator() -> Coordinator { Coordinator(controls: controls) }
    func makeUIView(context: Context) -> ImageScrollView {
        let scroll = ImageScrollView()
        scroll.minimumZoomScale = 1; scroll.maximumZoomScale = 6
        scroll.bouncesZoom = true; scroll.contentInsetAdjustmentBehavior = .never
        scroll.semanticContentAttribute = .forceLeftToRight
        scroll.showsVerticalScrollIndicator = false; scroll.showsHorizontalScrollIndicator = false
        scroll.delegate = context.coordinator
        scroll.isAccessibilityElement = true
        scroll.accessibilityLabel = "الصورة المكبرة"
        scroll.accessibilityHint = "استخدم أزرار التكبير والتصغير وإعادة الحجم"
        scroll.accessibilityIdentifier = "zoomCanvas"
        scroll.pictureView.contentMode = .scaleAspectFit
        scroll.pictureView.isUserInteractionEnabled = true
        scroll.pictureView.accessibilityElementsHidden = true
        scroll.addSubview(scroll.pictureView)
        let tap = UITapGestureRecognizer(target: context.coordinator, action: #selector(Coordinator.doubleTap(_:)))
        tap.numberOfTapsRequired = 2; scroll.pictureView.addGestureRecognizer(tap)
        context.coordinator.scroll = scroll
        return scroll
    }
    func updateUIView(_ scroll: ImageScrollView, context: Context) {
        let coordinator = context.coordinator
        coordinator.reduceMotion = reduceMotion
        if coordinator.id != id || coordinator.data != data {
            coordinator.id = id; coordinator.data = data
            scroll.pictureView.image = UIImage(data: data)
            scroll.fitImage(reset: true)
            scroll.accessibilityValue = "\(Int(scroll.zoomScale * 100)) بالمئة"
        }
        // Only explicit commands set a scale. Delegate reports never replay a target.
        if coordinator.handledSequence != controls.sequence {
            coordinator.handledSequence = controls.sequence
            let current = scroll.zoomScale
            let target: CGFloat
            switch controls.action {
            case .larger: target = min(6, current * 1.5)
            case .smaller: target = max(1, current / 1.5)
            case .fit: target = 1
            }
            scroll.setZoomScale(target, animated: !reduceMotion)
        }
    }
    final class Coordinator: NSObject, UIScrollViewDelegate {
        let controls: ZoomControls
        weak var scroll: ImageScrollView?
        var id = ""; var data = Data(); var handledSequence = 0
        var reduceMotion = false
        private var reportPending = false
        init(controls: ZoomControls) { self.controls = controls }
        func viewForZooming(in scrollView: UIScrollView) -> UIView? { scroll?.pictureView }
        func scrollViewDidZoom(_ scrollView: UIScrollView) {
            scroll?.centerImage()
            scrollView.accessibilityValue = "\(Int(scrollView.zoomScale * 100)) بالمئة"
            guard !reportPending else { return }
            reportPending = true
            DispatchQueue.main.async { [weak self] in
                guard let self = self, let scroll = self.scroll else { return }
                self.reportPending = false; self.controls.scale = scroll.zoomScale
            }
        }
        @objc func doubleTap(_ gesture: UITapGestureRecognizer) {
            guard let scroll = scroll else { return }
            if scroll.zoomScale > 1.05 { scroll.setZoomScale(1, animated: !reduceMotion) }
            else {
                let point = gesture.location(in: scroll.pictureView)
                let size = CGSize(width: scroll.bounds.width / 2.5, height: scroll.bounds.height / 2.5)
                scroll.zoom(to: CGRect(x: point.x - size.width / 2, y: point.y - size.height / 2, width: size.width, height: size.height), animated: !reduceMotion)
            }
        }
    }
}
final class ImageScrollView: UIScrollView {
    let pictureView = UIImageView()
    private var previousSize = CGSize.zero
    private var fitting = false
    override func layoutSubviews() {
        super.layoutSubviews()
        if bounds.size != previousSize { fitImage(reset: previousSize == .zero) }
    }
    func fitImage(reset: Bool) {
        guard !fitting, let image = pictureView.image, bounds.width > 0, bounds.height > 0 else { return }
        fitting = true
        // Preserve the focal point and scale when rotating; fit the actual image, not its letterboxing.
        let oldScale = reset ? CGFloat(1) : zoomScale
        let center = convert(CGPoint(x: bounds.midX, y: bounds.midY), to: pictureView)
        let normalized = CGPoint(x: pictureView.bounds.width > 0 ? center.x / pictureView.bounds.width : 0.5,
                                 y: pictureView.bounds.height > 0 ? center.y / pictureView.bounds.height : 0.5)
        previousSize = bounds.size
        setZoomScale(1, animated: false)
        let fit = min(bounds.width / image.size.width, bounds.height / image.size.height)
        let size = CGSize(width: image.size.width * fit, height: image.size.height * fit)
        pictureView.frame = CGRect(origin: .zero, size: size); contentSize = size
        setZoomScale(oldScale, animated: false); centerImage()
        if oldScale > 1 {
            let point = CGPoint(x: normalized.x * size.width * oldScale - bounds.width / 2,
                                y: normalized.y * size.height * oldScale - bounds.height / 2)
            contentOffset = CGPoint(x: min(max(-contentInset.left, point.x), max(-contentInset.left, contentSize.width - bounds.width + contentInset.right)),
                                    y: min(max(-contentInset.top, point.y), max(-contentInset.top, contentSize.height - bounds.height + contentInset.bottom)))
        } else { contentOffset = CGPoint(x: -contentInset.left, y: -contentInset.top) }
        fitting = false
    }
    func centerImage() {
        let horizontal = max(0, (bounds.width - pictureView.frame.width) / 2)
        let vertical = max(0, (bounds.height - pictureView.frame.height) / 2)
        let insets = UIEdgeInsets(top: vertical, left: horizontal, bottom: vertical, right: horizontal)
        if contentInset != insets { contentInset = insets }
    }
}

// Normalized image coordinates are independent of device rotation, text size and RTL.
struct SelectionBounds: Equatable {
    var x: Double = 0; var y: Double = 0; var width: Double = 1; var height: Double = 1
    var rect: CGRect { CGRect(x: x, y: y, width: width, height: height) }
    mutating func clamp() {
        x = min(max(0, x), 0.95); y = min(max(0, y), 0.95)
        width = min(max(0.05, width), 1 - x); height = min(max(0.05, height), 1 - y)
    }
}
struct ImageEditor: View {
    let image: UIImage
    // nil means success; an error keeps the draft open and visible.
    let done: (UIImage) -> String?
    @Environment(\.dismiss) private var dismiss
    @Environment(\.verticalSizeClass) private var verticalSize
    @State private var working: UIImage?
    @State private var undoImage: UIImage?
    @State private var canUndo = false
    @State private var undoWasChanged = false
    @State private var mode = 0
    @State private var bounds = SelectionBounds()
    @State private var changed = false
    @State private var error = ""
    @State private var confirmDiscard = false
    @State private var precise = false
    private var picture: UIImage { working ?? image }
    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(alignment: .leading, spacing: 20) {
                    SelectionCanvas(image: picture, bounds: $bounds, redacting: mode == 1)
                        .frame(height: verticalSize == .compact ? 180 : 250)
                    Picker("نوع التعديل", selection: $mode) { Text("قص").tag(0); Text("تغطية").tag(1) }
                        .pickerStyle(.segmented).accessibilityIdentifier("editMode")
                        .onChange(of: mode) { _ in resetBounds() }
                    Text(mode == 0 ? "حرّك الإطار واسحب مقبضه لتحديد الجزء الذي تريد الاحتفاظ به." : "حرّك التغطية فوق الجزء الخاص. تُدمج باللون الأسود في الصورة الناتجة.")
                        .font(.subheadline).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
                    DisclosureGroup("ضبط دقيق دون سحب", isExpanded: $precise) {
                        VStack(spacing: 16) {
                            boundSlider("المسافة من اليسار", key: \.x, range: 0...0.95)
                            boundSlider("المسافة من الأعلى", key: \.y, range: 0...0.95)
                            boundSlider("العرض", key: \.width, range: 0.05...1)
                            boundSlider("الارتفاع", key: \.height, range: 0.05...1)
                        }.padding(.top, 12)
                    }
                    ViewThatFits(in: .horizontal) {
                        HStack { undoButton; Spacer(); resetButton }
                        VStack(alignment: .leading) { undoButton; resetButton }
                    }
                    if !error.isEmpty { Text(error).foregroundStyle(.red).accessibilityIdentifier("editError") }
                    Text("التعديل على نسخة الهاتف. اختر حفظ لتستخدمها في النسخ أو المشاركة.")
                        .font(.footnote).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
                }.padding(20).frame(maxWidth: 680).frame(maxWidth: .infinity)
            }.background(ClipTheme.background)
                .clipBottomBar {
                    Button { apply() } label: { Text(mode == 0 ? "تطبيق القص" : "تطبيق التغطية").frame(maxWidth: .infinity, minHeight: 48) }
                        .clipPrimaryAction().accessibilityIdentifier("applyEdit")
                        .padding(.horizontal, 20).padding(.vertical, 12).background(DockSurface())
                }
                .navigationTitle("تعديل الصورة").navigationBarTitleDisplayMode(.inline)
                .toolbar {
                    ToolbarItem(placement: .cancellationAction) {
                        Button("إلغاء") { if changed { confirmDiscard = true } else { dismiss() } }
                            .frame(minHeight: 44).accessibilityIdentifier("cancelEdit").keyboardShortcut(.cancelAction)
                    }
                    ToolbarItem(placement: .confirmationAction) {
                        Button("حفظ") { error = done(picture) ?? "" }.frame(minHeight: 44).disabled(!changed)
                            .accessibilityIdentifier("saveEdit").keyboardShortcut("s", modifiers: .command)
                    }
                }
                .interactiveDismissDisabled(changed)
                .confirmationDialog("تجاهل التعديل؟", isPresented: $confirmDiscard, titleVisibility: .visible) {
                    Button("تجاهل التعديل", role: .destructive) { dismiss() }
                    Button("متابعة التعديل", role: .cancel) {}
                }
        }.presentationDragIndicator(.visible)
    }
    private var undoButton: some View {
        Button { working = undoImage; changed = undoWasChanged; canUndo = false; undoImage = nil; error = ""; resetBounds() } label: { Label("تراجع", systemImage: "arrow.uturn.backward") }
            .frame(minHeight: 44).disabled(!canUndo).accessibilityIdentifier("undoEdit").keyboardShortcut("z", modifiers: .command)
    }
    private var resetButton: some View {
        Button("استعادة الأصل") {
            if changed { undoImage = picture; undoWasChanged = changed; canUndo = true }
            working = nil; changed = false; error = ""; resetBounds()
        }.frame(minHeight: 44)
    }
    private func boundSlider(_ title: String, key: WritableKeyPath<SelectionBounds, Double>, range: ClosedRange<Double>) -> some View {
        VStack(alignment: .leading, spacing: 8) {
            Text("\(title) • \(Int(bounds[keyPath: key] * 100))٪").font(.subheadline)
            Slider(value: Binding(get: { bounds[keyPath: key] }, set: { bounds[keyPath: key] = $0; bounds.clamp() }), in: range)
                .accessibilityLabel(title).accessibilityValue("\(Int(bounds[keyPath: key] * 100)) بالمئة")
        }
    }
    private func resetBounds() { bounds = mode == 0 ? SelectionBounds() : SelectionBounds(x: 0.25, y: 0.25, width: 0.5, height: 0.25) }
    private func apply() {
        let source = picture
        guard let cg = source.cgImage else { error = "تعذّر قراءة الصورة"; return }
        let pixels = CGRect(x: bounds.rect.minX * CGFloat(cg.width), y: bounds.rect.minY * CGFloat(cg.height),
                            width: bounds.rect.width * CGFloat(cg.width), height: bounds.rect.height * CGFloat(cg.height))
            .integral.intersection(CGRect(x: 0, y: 0, width: cg.width, height: cg.height))
        let result: UIImage
        if mode == 0 {
            guard let cropped = cg.cropping(to: pixels) else { error = "تعذّر قص المنطقة المحددة"; return }
            result = UIImage(cgImage: cropped)
        } else {
            let format = UIGraphicsImageRendererFormat(); format.scale = 1
            result = UIGraphicsImageRenderer(size: CGSize(width: cg.width, height: cg.height), format: format).image { context in
                UIImage(cgImage: cg).draw(in: CGRect(x: 0, y: 0, width: cg.width, height: cg.height))
                UIColor.black.setFill(); context.fill(pixels)
            }
        }
        // One undo step bounds memory; Reset always returns to the original.
        undoImage = working; undoWasChanged = changed; canUndo = true
        working = result; changed = true; error = ""
        if mode == 0 { resetBounds() }
        UIAccessibility.post(notification: .announcement, argument: "تم تطبيق التعديل؛ يمكنك التراجع أو الحفظ")
    }
}
struct SelectionCanvas: View {
    let image: UIImage
    @Binding var bounds: SelectionBounds
    let redacting: Bool
    @State private var dragStart: SelectionBounds?
    @GestureState private var dragging = false
    var body: some View {
        GeometryReader { proxy in
            let ratio = min(proxy.size.width / image.size.width, proxy.size.height / image.size.height)
            let size = CGSize(width: image.size.width * ratio, height: image.size.height * ratio)
            ZStack(alignment: .topLeading) {
                Image(uiImage: image).resizable().frame(width: size.width, height: size.height).accessibilityHidden(true)
                Rectangle().fill(redacting ? Color.black : Color.black.opacity(0.08))
                    .overlay(Rectangle().strokeBorder(.white, lineWidth: 3))
                    .overlay(Rectangle().strokeBorder(ClipTheme.accent, lineWidth: 1))
                    .frame(width: bounds.rect.width * size.width, height: bounds.rect.height * size.height)
                    .contentShape(Rectangle())
                    .gesture(move(size: size))
                    .overlay(alignment: .bottomTrailing) {
                        Image(systemName: "arrow.up.left.and.arrow.down.right").font(.body.bold())
                            .foregroundStyle(ClipTheme.onAccent).frame(width: 44, height: 44)
                            .background(ClipTheme.accent, in: RoundedRectangle(cornerRadius: 8))
                            .contentShape(Rectangle()).highPriorityGesture(resize(size: size))
                            .accessibilityHidden(true)
                    }
                    .offset(x: bounds.rect.minX * size.width, y: bounds.rect.minY * size.height)
            }.frame(width: size.width, height: size.height)
                .frame(width: proxy.size.width, height: proxy.size.height)
                .environment(\.layoutDirection, .leftToRight)
                .accessibilityElement(children: .ignore)
                .accessibilityLabel("منطقة التعديل؛ استخدم الضبط الدقيق لتغيير الحدود دون سحب")
                .accessibilityValue("يسار \(Int(bounds.x * 100))، أعلى \(Int(bounds.y * 100))، عرض \(Int(bounds.width * 100))، ارتفاع \(Int(bounds.height * 100)) بالمئة")
                .accessibilityIdentifier("selectionCanvas")
                .onChange(of: proxy.size) { _ in dragStart = nil }
                .onChange(of: dragging) { active in if !active { dragStart = nil } }
        }
    }
    private func move(size: CGSize) -> some Gesture {
        DragGesture(minimumDistance: 2).updating($dragging) { _, state, _ in state = true }.onChanged { value in
            if dragStart == nil { dragStart = bounds }
            guard let start = dragStart else { return }
            bounds.x = min(max(0, start.x + value.translation.width / size.width), 1 - start.width)
            bounds.y = min(max(0, start.y + value.translation.height / size.height), 1 - start.height)
        }.onEnded { _ in dragStart = nil }
    }
    private func resize(size: CGSize) -> some Gesture {
        DragGesture(minimumDistance: 2).updating($dragging) { _, state, _ in state = true }.onChanged { value in
            if dragStart == nil { dragStart = bounds }
            guard let start = dragStart else { return }
            bounds.width = start.width + value.translation.width / size.width
            bounds.height = start.height + value.translation.height / size.height
            bounds.clamp()
        }.onEnded { _ in dragStart = nil }
    }
}
