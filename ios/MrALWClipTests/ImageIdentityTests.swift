import XCTest
import UIKit
@testable import MrALWClip

final class ImageIdentityTests: XCTestCase {
    private func image(_ color: UIColor) -> UIImage {
        UIGraphicsImageRenderer(size: CGSize(width: 32, height: 24)).image { ctx in
            color.setFill(); ctx.fill(CGRect(x: 0, y: 0, width: 32, height: 24))
        }
    }
    func testIncomingCaptureCannotRedirectAnOpenEditor() {
        let model = ClipModel(); model.loadPreview()
        let originalID = model.selectedID
        let deadline = model.selected!.deadline
        model.interactionID = originalID
        let incoming = image(.red).pngData()!
        model.receiveImage(id: "incoming", data: incoming, remaining: 120)
        XCTAssertEqual(model.selectedID, originalID)
        XCTAssertTrue(model.replaceImage(image(.black), id: originalID))
        XCTAssertTrue(model.items.first(where: { $0.id == originalID })!.edited)
        XCTAssertEqual(model.items.first(where: { $0.id == originalID })!.deadline, deadline)
        XCTAssertEqual(model.items.first(where: { $0.id == "incoming" })!.data, incoming)
        XCTAssertFalse(model.items.first(where: { $0.id == "incoming" })!.edited)
        model.interactionID = nil
        model.receiveImage(id: "next", data: incoming, remaining: 120)
        XCTAssertEqual(model.selectedID, "next")
        model.clear()
    }
    func testExpiredEditCannotModifyAnotherLiveImage() {
        let model = ClipModel(); model.loadPreview()
        let expiredID = model.selectedID
        model.items[0].deadline = ProcessInfo.processInfo.systemUptime - 1
        model.sweep()
        let remaining = model.items.map(\.data)
        XCTAssertFalse(model.replaceImage(image(.black), id: expiredID))
        XCTAssertEqual(model.items.map(\.data), remaining)
        XCTAssertTrue(model.items.allSatisfy { !$0.edited })
        model.clear()
    }
}
