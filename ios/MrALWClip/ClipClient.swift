import Foundation
import Network
import Security
import CryptoKit
import ImageIO

struct RemoteImage: Decodable {
    let id: String
    let width: Int
    let height: Int
    let remaining: Double
}
struct Reply: Decodable {
    let type: String
    let id: String?
    let png: String?
    let width: Int?
    let height: Int?
    let remaining: Double?
    let features: Int?
    let items: [RemoteImage]?
}
enum ClipEvent {
    case connected
    case catalog([RemoteImage], String)
    case image(String, Data, Double)
    case empty
    case failed
}

final class ClipClient {
    private let queue = DispatchQueue(label: "com.mralw.clip.transport")
    private var connection: NWConnection?
    private var generation = UUID()
    private var watchdog: DispatchWorkItem?
    private var lastID = ""
    private var known = Set<String>()
    private var acknowledgements: [(String, String)] = []
    private var modern = false
    private let pairing: Pairing
    private let onEvent: (ClipEvent) -> Void
    init(pairing: Pairing, onEvent: @escaping (ClipEvent) -> Void) {
        self.pairing = pairing; self.onEvent = onEvent
    }
    func start() { queue.async { [weak self] in self?.connect() } }
    func stop() {
        queue.async { [weak self] in
            self?.generation = UUID(); self?.watchdog?.cancel(); self?.connection?.cancel()
            self?.connection = nil; self?.known.removeAll(); self?.acknowledgements.removeAll()
        }
    }
    func copied(_ id: String) {
        queue.async { [weak self] in
            guard let self = self, self.modern, self.known.contains(id) else { return }
            if self.acknowledgements.count < 10 { self.acknowledgements.append((id, "copied")) }
        }
    }
    private func emit(_ event: ClipEvent) {
        let callback = onEvent; DispatchQueue.main.async { callback(event) }
    }
    private func fail(_ id: UUID) {
        guard id == generation else { return }
        generation = UUID(); watchdog?.cancel(); connection?.cancel(); connection = nil
        known.removeAll(); acknowledgements.removeAll(); emit(.failed)
    }
    private func armTimeout(_ id: UUID) {
        watchdog?.cancel()
        let task = DispatchWorkItem { [weak self] in self?.fail(id) }
        watchdog = task; queue.asyncAfter(deadline: .now() + 15, execute: task)
    }
    private func connect() {
        connection?.cancel(); generation = UUID()
        let id = generation; let expectedPin = pairing.pin
        let tls = NWProtocolTLS.Options()
        sec_protocol_options_set_min_tls_protocol_version(tls.securityProtocolOptions, .TLSv12)
        sec_protocol_options_set_verify_block(tls.securityProtocolOptions, { _, trust, complete in
            let reference = sec_trust_copy_ref(trust).takeRetainedValue()
            guard let certificate = SecTrustGetCertificateAtIndex(reference, 0) else { complete(false); return }
            let der = SecCertificateCopyData(certificate) as Data
            let actual = SHA256.hash(data: der).map { String(format: "%02x", $0) }.joined()
            complete(actual == expectedPin)
        }, queue)
        let peer = NWConnection(host: NWEndpoint.Host(pairing.host),
             port: NWEndpoint.Port(rawValue: pairing.port)!, using: NWParameters(tls: tls, tcp: NWProtocolTCP.Options()))
        connection = peer; lastID = ""; known.removeAll(); modern = false
        peer.stateUpdateHandler = { [weak self] state in
            guard let self = self, id == self.generation else { return }
            switch state {
            case .ready:
                self.request(["type": "hello", "v": 1, "features": 2, "token": self.pairing.token], id: id) { reply, _ in
                    guard reply.type == "ready" else { self.fail(id); return }
                    self.modern = reply.features == 2; self.emit(.connected); self.poll(id)
                }
            case .failed, .waiting: self.fail(id)
            default: break
            }
        }
        armTimeout(id); peer.start(queue: queue)
    }
    private func send(_ object: [String: Any], id: UUID, done: @escaping () -> Void) {
        guard id == generation, let peer = connection,
              let payload = try? JSONSerialization.data(withJSONObject: object), !payload.isEmpty,
              payload.count <= 4096 else { fail(id); return }
        var size = UInt32(payload.count).bigEndian
        var frame = withUnsafeBytes(of: &size) { Data($0) }; frame.append(payload); armTimeout(id)
        peer.send(content: frame, completion: .contentProcessed { [weak self] error in
            guard let self = self, id == self.generation else { return }
            if error != nil { self.fail(id) } else { done() }
        })
    }
    private func receiveExact(_ count: Int, collected: Data = Data(), id: UUID, done: @escaping (Data) -> Void) {
        guard id == generation, let peer = connection else { return }
        let needed = count - collected.count
        if needed == 0 { done(collected); return }
        peer.receive(minimumIncompleteLength: 1, maximumLength: min(needed, 65536)) { [weak self] data, _, complete, error in
            guard let self = self, id == self.generation else { return }
            guard error == nil, let data = data, !data.isEmpty else { self.fail(id); return }
            var result = collected; result.append(data)
            if result.count == count { done(result) }
            else if complete { self.fail(id) }
            else { self.receiveExact(count, collected: result, id: id, done: done) }
        }
    }
    private func request(_ object: [String: Any], id: UUID, done: @escaping (Reply, Double) -> Void) {
        let started = ProcessInfo.processInfo.systemUptime
        send(object, id: id) { [weak self] in
            guard let self = self else { return }
            self.receiveExact(4, id: id) { header in
                let size = header.reduce(UInt32(0)) { ($0 << 8) | UInt32($1) }
                guard size > 0 && size <= 12 * 1024 * 1024 else { self.fail(id); return }
                self.receiveExact(Int(size), id: id) { payload in
                    guard let reply = try? JSONDecoder().decode(Reply.self, from: payload) else { self.fail(id); return }
                    self.watchdog?.cancel()
                    done(reply, ProcessInfo.processInfo.systemUptime - started)
                }
            }
        }
    }
    private func accept(_ reply: Reply, elapsed: Double, generation id: UUID) -> Bool {
        guard let itemID = reply.id, itemID.utf8.count == 32,
              let raw = reply.png, raw.utf8.count <= 11_184_812,
              let remaining = reply.remaining, remaining.isFinite, remaining > 0, remaining <= 900,
              let png = Data(base64Encoded: raw), png.count <= 8 * 1024 * 1024,
              png.starts(with: [137, 80, 78, 71, 13, 10, 26, 10]),
              let source = CGImageSourceCreateWithData(png as CFData, nil),
              let info = CGImageSourceCopyPropertiesAtIndex(source, 0, nil) as? [CFString: Any],
              let width = info[kCGImagePropertyPixelWidth] as? Int,
              let height = info[kCGImagePropertyPixelHeight] as? Int,
              width > 0, height > 0, width <= 16_000_000 / height,
              width == reply.width, height == reply.height else { fail(id); return false }
        if remaining > elapsed {
            known.insert(itemID); emit(.image(itemID, png, remaining - elapsed))
            if modern && acknowledgements.count < 10 { acknowledgements.append((itemID, "received")) }
        }
        return true
    }
    private func poll(_ id: UUID) {
        guard id == generation else { return }
        if modern && !acknowledgements.isEmpty {
            let (item, stage) = acknowledgements.removeFirst()
            request(["type": "ack", "id": item, "stage": stage], id: id) { reply, _ in
                guard reply.type == "ok" else { self.fail(id); return }; self.poll(id)
            }
            return
        }
        var command: [String: Any] = ["type": "get", "since": lastID]
        if modern { command["wait"] = 3 }
        request(command, id: id) { [weak self] reply, elapsed in
            guard let self = self else { return }
            switch reply.type {
            case "image":
                guard self.accept(reply, elapsed: elapsed, generation: id) else { return }
                self.lastID = reply.id ?? ""
            case "empty": self.lastID = ""; self.known.removeAll(); self.emit(.empty)
            case "same": break
            default: self.fail(id); return
            }
            if self.modern { self.catalog(id) }
            else { self.next(id) }
        }
    }
    private func catalog(_ id: UUID) {
        request(["type": "history"], id: id) { reply, elapsed in
            guard reply.type == "history", let items = reply.items, items.count <= 5,
                  Set(items.map(\.id)).count == items.count,
                  items.allSatisfy({ $0.id.utf8.count == 32 && $0.width > 0 && $0.height > 0 &&
                    $0.width <= 16_000_000 / $0.height && $0.remaining.isFinite && $0.remaining > 0 && $0.remaining <= 900 })
            else { self.fail(id); return }
            let valid = items.filter { $0.remaining > elapsed }.map {
                RemoteImage(id: $0.id, width: $0.width, height: $0.height, remaining: $0.remaining - elapsed)
            }
            self.known.formIntersection(Set(valid.map(\.id)))
            self.emit(.catalog(valid, valid.first?.id ?? ""))
            self.fetchMissing(valid.filter { !self.known.contains($0.id) }.map(\.id), generation: id)
        }
    }
    private func fetchMissing(_ ids: [String], generation id: UUID) {
        guard let first = ids.first else { next(id); return }
        request(["type": "fetch", "id": first], id: id) { reply, elapsed in
            if reply.type == "image" {
                guard reply.id == first, self.accept(reply, elapsed: elapsed, generation: id) else { return }
            } else if reply.type != "empty" { self.fail(id); return }
            self.fetchMissing(Array(ids.dropFirst()), generation: id)
        }
    }
    private func next(_ id: UUID) {
        queue.asyncAfter(deadline: .now() + (modern ? 0.2 : 1)) { [weak self] in self?.poll(id) }
    }
}
