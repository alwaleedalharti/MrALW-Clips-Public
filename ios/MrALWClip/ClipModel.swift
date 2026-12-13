import SwiftUI
import UIKit
import UniformTypeIdentifiers
import Vision
import ImageIO

struct ClipItem: Identifiable {
    let id: String
    var data: Data
    var deadline: Double
    var thumbnail: UIImage
    var edited: Bool = false
}

final class ClipModel: ObservableObject {
    @Published var pairing: Pairing? = PreviewMode.enabled ? nil : PairingKeychain.load()
    @Published var items: [ClipItem] = []
    @Published var selectedID = ""
    @Published var status = "اربط الكمبيوتر لاستقبال الصور"
    @Published var connected = false
    @Published var receiving = true
    @Published var clock = ProcessInfo.processInfo.systemUptime
    @Published var autoCopy = UserDefaults.standard.bool(forKey: "autoCopy") {
        didSet { UserDefaults.standard.set(autoCopy, forKey: "autoCopy") }
    }
    @Published var haptics = UserDefaults.standard.object(forKey: "haptics") as? Bool ?? true {
        didSet { UserDefaults.standard.set(haptics, forKey: "haptics") }
    }
    @Published var theme = UserDefaults.standard.string(forKey: "theme") ?? "system" {
        didSet { UserDefaults.standard.set(theme, forKey: "theme") }
    }
    @Published var recognizedText = ""
    @Published var recognizing = false
    @Published var textLanguages = ""
    @Published var copiedID = ""
    // Hold the user's current image while a preview/editor/text sheet is open.
    var interactionID: String?
    private var recognitionRequest: VNRecognizeTextRequest?
    private var client: ClipClient?
    private var session = UUID()
    private var active = false
    private var retry: DispatchWorkItem?
    private var timer: Timer?
    private var latestID = ""
    private var autoCopiedID = ""
    private var catalogOrder: [String] = []
    private var ocrOperation = UUID()
    var selected: ClipItem? { items.first { $0.id == selectedID } }
    var image: UIImage? { selected.flatMap { UIImage(data: $0.data) } }
    var remaining: Int { max(0, Int((selected?.deadline ?? 0) - clock)) }
    var colorScheme: ColorScheme? { theme == "dark" ? .dark : theme == "light" ? .light : nil }

    func pair(_ value: Pairing) {
        do { try PairingKeychain.save(value); pairing = value; receiving = true; connect() }
        catch { status = "تعذّر حفظ الربط؛ تحقق من التثبيت بهوية التوقيع نفسها" }
    }
    func setActive(_ value: Bool) {
        active = value
        if value {
            timer?.invalidate()
            timer = Timer.scheduledTimer(withTimeInterval: 1, repeats: true) { [weak self] _ in self?.sweep() }
            connect()
        } else {
            timer?.invalidate(); timer = nil; disconnect(); clear()
        }
    }
    func sweep() {
        clock = ProcessInfo.processInfo.systemUptime
        let had = selected != nil
        items.removeAll { $0.deadline <= clock }
        if selected == nil { selectedID = items.first?.id ?? ""; recognizedText = ""; cancelText() }
        if had && items.isEmpty { status = "انتهت صلاحية الصورة؛ التقط صورة جديدة" }
    }
    func disconnect() {
        session = UUID(); retry?.cancel(); retry = nil; client?.stop(); client = nil; connected = false
    }
    func toggleReceiving() {
        receiving.toggle()
        if receiving { connect() }
        else { disconnect(); clear(); status = "الاستقبال متوقف مؤقتًا على الهاتف" }
    }
    func connect() {
        guard !PreviewMode.enabled else { return }
        disconnect()
        guard active, receiving, let pairing = pairing else { return }
        status = "جاري الاتصال بالكمبيوتر…"
        let current = session
        let transport = ClipClient(pairing: pairing) { [weak self] event in
            guard let self = self, self.session == current, self.active, self.receiving else { return }
            switch event {
            case .connected: self.connected = true; self.status = "متصل • جاهز لاستقبال صورك"
            case .catalog(let remote, let newest):
                let live = Set(remote.map(\.id)); self.catalogOrder = remote.map(\.id); self.latestID = newest
                self.items.removeAll { !live.contains($0.id) }
                for meta in remote {
                    if let index = self.items.firstIndex(where: { $0.id == meta.id }) {
                        // Catalog reads never extend an image's lifetime.
                        self.items[index].deadline = min(self.items[index].deadline, ProcessInfo.processInfo.systemUptime + meta.remaining)
                    }
                }
                self.items.sort { (self.catalogOrder.firstIndex(of: $0.id) ?? 5) < (self.catalogOrder.firstIndex(of: $1.id) ?? 5) }
                if self.selected == nil { self.selectedID = self.items.first?.id ?? "" }
                self.maybeAutoCopy()
            case .image(let id, let data, let remaining):
                self.receiveImage(id: id, data: data, remaining: remaining)
            case .empty: self.clear()
            case .failed:
                self.connected = false; self.clear()
                self.status = "تعذّر الاتصال؛ تحقق من الشبكة وصلاحياتها وجدار Windows"
                let retry = DispatchWorkItem { [weak self] in self?.connect() }
                self.retry = retry; DispatchQueue.main.asyncAfter(deadline: .now() + 3, execute: retry)
            }
        }
        client = transport; transport.start()
    }
    // Shared transport event boundary; native regression tests use in-memory fixtures.
    func receiveImage(id: String, data: Data, remaining: Double) {
        guard let thumb = Self.thumbnail(data) else { return }
        let isNewLatest = catalogOrder.isEmpty || !catalogOrder.contains(id)
        if let index = items.firstIndex(where: { $0.id == id }) {
            items[index].deadline = min(items[index].deadline, ProcessInfo.processInfo.systemUptime + remaining)
        } else {
            items.append(ClipItem(id: id, data: data, deadline: ProcessInfo.processInfo.systemUptime + remaining, thumbnail: thumb))
        }
        if isNewLatest {
            latestID = id
            if interactionID == nil { select(id) }
        }
        items.sort { (catalogOrder.firstIndex(of: $0.id) ?? -1) < (catalogOrder.firstIndex(of: $1.id) ?? -1) }
        while items.count > 5 || items.reduce(0, { $0 + $1.data.count }) > 24 * 1024 * 1024 { items.removeLast() }
        status = "وصلت الصورة • جاهزة للنسخ"; sweep(); maybeAutoCopy()
    }
    private func maybeAutoCopy() {
        guard autoCopy, latestID != autoCopiedID, items.contains(where: { $0.id == latestID }) else { return }
        copyImage(id: latestID); autoCopiedID = latestID
    }
    func select(_ id: String) { selectedID = id; cancelText(); recognizedText = ""; sweep() }
    @discardableResult func copyImage(id: String? = nil) -> Bool {
        guard active, let item = items.first(where: { $0.id == (id ?? selectedID) }),
              item.deadline > ProcessInfo.processInfo.systemUptime else { sweep(); return false }
        UIPasteboard.general.setItems([[UTType.png.identifier: item.data]], options: [
            .localOnly: true, .expirationDate: Date().addingTimeInterval(item.deadline - ProcessInfo.processInfo.systemUptime)])
        client?.copied(item.id)
        if haptics { UINotificationFeedbackGenerator().notificationOccurred(.success) }
        copiedID = item.id
        status = "تم النسخ • انتقل إلى تطبيقك والصق الصورة"
        UIAccessibility.post(notification: .announcement, argument: "تم نسخ الصورة")
        return true
    }
    @discardableResult func replaceImage(_ image: UIImage, id: String) -> Bool {
        guard active, let index = items.firstIndex(where: { $0.id == id }),
              items[index].deadline > ProcessInfo.processInfo.systemUptime,
              let data = image.pngData(), data.count <= 8 * 1024 * 1024,
              let thumb = Self.thumbnail(data) else { status = "تعذّر تطبيق التعديل؛ قد تكون الصورة انتهت أو كبيرة"; return false }
        let others = items.enumerated().filter { $0.offset != index }.reduce(0) { $0 + $1.element.data.count }
        guard others + data.count <= 24 * 1024 * 1024 else { status = "الذاكرة المؤقتة ممتلئة"; return false }
        items[index].data = data; items[index].thumbnail = thumb; items[index].edited = true
        copiedID = ""; recognizedText = ""; cancelText(); status = "تم تعديل النسخة على الهاتف؛ الأصل على الكمبيوتر لم يتغيّر"
        if haptics { UINotificationFeedbackGenerator().notificationOccurred(.success) }
        return true
    }
    func cancelText() {
        recognitionRequest?.cancel(); recognitionRequest = nil
        recognizing = false; ocrOperation = UUID()
    }
    func extractText() {
        guard !recognizing, let item = selected else { return }
        recognizing = true; recognizedText = ""; ocrOperation = UUID(); let operation = ocrOperation; let current = session; let selected = item.id; let data = item.data
        let request = VNRecognizeTextRequest(); recognitionRequest = request
        DispatchQueue.global(qos: .userInitiated).async { [weak self] in
            request.recognitionLevel = .accurate; request.usesLanguageCorrection = true
            var result = ""; var languages = ""; var recognitionFailed = false
            do {
                let supported = try request.supportedRecognitionLanguages()
                let preferred = Array(supported.filter { $0.hasPrefix("ar") }.prefix(1)) + ["en-US"].filter { supported.contains($0) }
                if !preferred.isEmpty { request.recognitionLanguages = preferred }
                request.automaticallyDetectsLanguage = true
                languages = supported.contains(where: { $0.hasPrefix("ar") }) ? "العربية مدعومة على هذا الجهاز" : "العربية غير متاحة في محرك التعرف الحالي؛ الدقة تعتمد على اللغة"
                try VNImageRequestHandler(data: data).perform([request])
                result = request.results?.compactMap { $0.topCandidates(1).first?.string }.joined(separator: "\n") ?? ""
            } catch { recognitionFailed = true }
            DispatchQueue.main.async {
                guard let self = self, self.session == current, self.ocrOperation == operation, self.selectedID == selected, self.active,
                      (self.selected?.deadline ?? 0) > ProcessInfo.processInfo.systemUptime else { return }
                self.recognitionRequest = nil; self.recognizing = false; self.recognizedText = result; self.textLanguages = languages
                self.status = recognitionFailed ? "تعذّر استخراج النص" : result.isEmpty ? "لم أجد نصًا واضحًا في الصورة" : "استُخرج النص محليًا؛ راجعه قبل نسخه"
            }
        }
    }
    @discardableResult func copyText(_ text: String) -> Bool {
        guard active, remaining > 0, !text.isEmpty else { return false }
        UIPasteboard.general.setItems([[UTType.utf8PlainText.identifier: text]], options: [
            .localOnly: true, .expirationDate: Date().addingTimeInterval(Double(remaining))])
        status = "تم نسخ النص المستخرج"
        if haptics { UINotificationFeedbackGenerator().notificationOccurred(.success) }
        UIAccessibility.post(notification: .announcement, argument: status)
        return true
    }
    func clear() {
        items.removeAll(); selectedID = ""; catalogOrder = []; latestID = ""; autoCopiedID = ""
        recognizedText = ""; cancelText(); textLanguages = ""; copiedID = ""; interactionID = nil
    }
    func forget() { disconnect(); clear(); PairingKeychain.delete(); pairing = nil; status = "تم حذف الربط؛ لإلغاء الرمز القديم استخدم إعداد الربط في الكمبيوتر" }
    static func thumbnail(_ data: Data) -> UIImage? {
        guard let source = CGImageSourceCreateWithData(data as CFData, nil),
              let cg = CGImageSourceCreateThumbnailAtIndex(source, 0, [kCGImageSourceCreateThumbnailFromImageAlways: true,
                kCGImageSourceThumbnailMaxPixelSize: 720, kCGImageSourceCreateThumbnailWithTransform: true] as CFDictionary) else { return nil }
        return UIImage(cgImage: cg)
    }
    func loadPreview() {
        #if DEBUG
        active = true
        // Simulator fixtures never create a transport or write pairing credentials.
        let picture = UIGraphicsImageRenderer(size: CGSize(width: 960, height: 600)).image { ctx in
            UIColor(red: 0.08, green: 0.14, blue: 0.22, alpha: 1).setFill(); ctx.fill(CGRect(x: 0, y: 0, width: 960, height: 600))
            let attributes: [NSAttributedString.Key: Any] = [.font: UIFont.systemFont(ofSize: 46, weight: .bold), .foregroundColor: UIColor.white]
            ("MrALW Clip\nWindows → iPhone\nصورتك جاهزة للصق" as NSString).draw(in: CGRect(x: 64, y: 100, width: 820, height: 400), withAttributes: attributes)
        }
        let data = picture.pngData()!
        items = (0..<3).map { ClipItem(id: "preview-\($0)", data: data, deadline: ProcessInfo.processInfo.systemUptime + Double(300 - $0 * 20), thumbnail: picture) }
        selectedID = "preview-0"; connected = true; status = "متصل • الصورة جاهزة"; clock = ProcessInfo.processInfo.systemUptime
        timer?.invalidate()
        timer = Timer.scheduledTimer(withTimeInterval: 1, repeats: true) { [weak self] _ in self?.sweep() }
        #endif
    }
}
