# Wire contract v1

TCP port 45831 by default, TLS 1.2+; certificate pin must pass before sending credentials. Frames are 4-byte big-endian unsigned byte length + UTF-8 JSON object. Zero length is invalid. Commands are limited to 4096 bytes and replies to 12582912 bytes.

Client first sends `{"type":"hello","v":1,"token":"<64 lowercase hex chars>"}`. Server replies `{"type":"ready"}` or `{"type":"denied"}` and closes denied sessions.

Client polls `{"type":"get","since":"<last image id or empty string>"}` once per second. Reply:

- `{"type":"empty"}`: no image, or image expired/cleared. Client clears the in-app preview and resets its last id. It does not clear another app's clipboard.
- `{"type":"same"}`: last id is still current. Client must not renew its image or pasteboard deadline.
- `{"type":"image","id":"<32 hex chars>","png":"<base64>","width":32,"height":20,"remaining":298.5}`: new image, dimensions verified against PNG, remaining seconds capped at 300. Client conservatively subtracts response duration and uses a monotonic clock for its memory deadline. Pasteboard expirationDate is the current wall-clock time plus the remaining deadline, as required by UIKit.

Only server-to-client image transfer exists; there is no client upload or text route. A capture creates a fresh random id even if the image bytes match a previous capture. A new capture replaces the existing in-app image. Pausing/stopping clears the server image.

QR: `mralwclip://pair?data=<unpadded base64url JSON>`. Decoded JSON is `{"v":1,"host":"192.168.1.7","port":45831,"pin":"<SHA256 leaf DER hex>","token":"<random 32-byte hex>"}`. QR data is never sent to cloud services. URI handling is inside the app's camera scanner; this build does not register a public URL launch handler.


## Compatible feature level 2
Pairing and hello v remain 1. New hello includes features:2; ready echoes features:2. Old clients receive the original ready response. New clients fall back to legacy polling if features is absent. Negotiated commands: history → metadata-only items in newest-first order (id,width,height,remaining); fetch with id → image or empty; ack with id and stage received/copied → ok. get optionally sets wait in [0,3] seconds. Max five history entries; image frames remain separate and bounded. Maximum supported remaining lifetime is 900 seconds. Old iOS 0.1 accepts only 300 seconds and should be used with five-minute latest-only settings.
