import Foundation
import Security

struct Pairing: Codable {
    let v: Int
    let host: String
    let port: UInt16
    let pin: String
    let token: String

    static func parse(_ text: String) throws -> Pairing {
        guard text.utf8.count < 2048,
              let url = URLComponents(string: text), url.scheme == "mralwclip",
              url.host == "pair", url.path.isEmpty,
              let raw = url.queryItems?.first(where: { $0.name == "data" })?.value else {
            throw ClipError.invalidPairing
        }
        var encoded = raw.replacingOccurrences(of: "-", with: "+")
            .replacingOccurrences(of: "_", with: "/")
        encoded += String(repeating: "=", count: (4 - encoded.count % 4) % 4)
        guard let data = Data(base64Encoded: encoded) else { throw ClipError.invalidPairing }
        let pair = try JSONDecoder().decode(Pairing.self, from: data)
        guard pair.v == 1, pair.port > 0, privateIPv4(pair.host),
              validHex(pair.pin), validHex(pair.token) else { throw ClipError.invalidPairing }
        return pair
    }

    private static func validHex(_ value: String) -> Bool {
        value.utf8.count == 64 && value.utf8.allSatisfy {
            (48...57).contains($0) || (97...102).contains($0)
        }
    }

    private static func privateIPv4(_ host: String) -> Bool {
        let parts = host.split(separator: ".", omittingEmptySubsequences: false)
        guard parts.count == 4 else { return false }
        var octets = [Int]()
        for part in parts {
            guard part.utf8.allSatisfy({ (48...57).contains($0) }),
                  let value = Int(part), (0...255).contains(value), String(value) == String(part) else { return false }
            octets.append(value)
        }
        return octets[0] == 10 || (octets[0] == 172 && (16...31).contains(octets[1]))
            || (octets[0] == 192 && octets[1] == 168)
    }
}

enum ClipError: Error {
    case invalidPairing, invalidFrame, disconnected, keychain
}

enum PairingKeychain {
    // No App Group or custom Keychain entitlement required.
    private static let query: [String: Any] = [
        kSecClass as String: kSecClassGenericPassword,
        kSecAttrService as String: "com.mralw.clip.pairing",
        kSecAttrAccount as String: "pc"
    ]

    static func load() -> Pairing? {
        var request = query
        request[kSecReturnData as String] = true
        request[kSecMatchLimit as String] = kSecMatchLimitOne
        var result: CFTypeRef?
        guard SecItemCopyMatching(request as CFDictionary, &result) == errSecSuccess,
              let data = result as? Data else { return nil }
        return try? JSONDecoder().decode(Pairing.self, from: data)
    }

    static func save(_ pairing: Pairing) throws {
        let data = try JSONEncoder().encode(pairing)
        let attributes: [String: Any] = [
            kSecValueData as String: data,
            kSecAttrAccessible as String: kSecAttrAccessibleWhenUnlockedThisDeviceOnly,
            kSecAttrSynchronizable as String: false
        ]
        let status = SecItemUpdate(query as CFDictionary, attributes as CFDictionary)
        if status == errSecItemNotFound {
            var insert = query
            attributes.forEach { insert[$0.key] = $0.value }
            guard SecItemAdd(insert as CFDictionary, nil) == errSecSuccess else { throw ClipError.keychain }
        } else if status != errSecSuccess {
            throw ClipError.keychain
        }
    }

    static func delete() { SecItemDelete(query as CFDictionary) }
}
