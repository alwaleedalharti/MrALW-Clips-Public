import XCTest

final class InteractionTests: XCTestCase {
    private var app: XCUIApplication!
    override func setUp() {
        super.setUp(); continueAfterFailure = false
        XCUIDevice.shared.orientation = .portrait
        app = XCUIApplication()
    }
    override func tearDown() { app.terminate(); XCUIDevice.shared.orientation = .portrait; super.tearDown() }
    private func launch(_ arguments: [String] = []) {
        app.launchArguments = ["--ui-preview"] + arguments
        app.launch()
        XCTAssertTrue(app.buttons["copyImage"].waitForExistence(timeout: 10))
    }
    private func capture(_ name: String) {
        let shot = XCTAttachment(screenshot: XCUIScreen.main.screenshot()); shot.name = name; shot.lifetime = .keepAlways; add(shot)
    }
    private func wait(_ element: XCUIElement, _ predicate: String, timeout: TimeInterval = 6) {
        XCTAssertEqual(XCTWaiter.wait(for: [XCTNSPredicateExpectation(predicate: NSPredicate(format: predicate), object: element)], timeout: timeout), .completed)
    }
    func testCopyRemainsAvailableAndHistoryChangesSelection() {
        launch()
        let copy = app.buttons["copyImage"]
        XCTAssertTrue(copy.isHittable); copy.tap(); XCTAssertTrue(copy.label.contains("تم النسخ"))
        for id in ["shareImage", "editImage", "extractText"] { XCTAssertTrue(app.buttons[id].isHittable) }
        let receive = app.scrollViews["receiveScroll"]
        XCTAssertTrue(receive.exists); receive.swipeUp()
        XCTAssertTrue(copy.isHittable)
        let older = app.buttons["history-1"]
        XCTAssertTrue(older.waitForExistence(timeout: 3))
        // Native iOS 26 tab controls introduce their own scroll hierarchy.
        // Scroll the image content and verify the target clears the dock.
        for _ in 0..<3 {
            if older.frame.maxY <= app.buttons["shareImage"].frame.minY { break }
            receive.swipeUp()
        }
        let dockFrame = app.buttons["shareImage"].frame
        print("History target: \(older.frame); scroll: \(receive.frame); dock: \(dockFrame)")
        capture("history-before-selection")
        XCTAssertLessThanOrEqual(older.frame.maxY, app.buttons["shareImage"].frame.minY)
        XCTAssertTrue(older.isHittable); older.tap()
        wait(copy, "NOT (label CONTAINS 'تم النسخ')")
        XCTAssertTrue(older.isSelected)
        copy.tap(); XCTAssertTrue(copy.label.contains("تم النسخ"))
        capture("copy-and-history")
    }
    func testFloatingControlsRemainInsideLandscapeSafeArea() {
        launch()
        XCUIDevice.shared.orientation = .landscapeLeft
        let controls = ["copyImage", "shareImage", "editImage", "extractText"].map { app.buttons[$0] }
        let landscape = XCTNSPredicateExpectation(predicate: NSPredicate { _, _ in
            let window = self.app.windows.firstMatch.frame
            return window.width > window.height && controls.allSatisfy {
                $0.isHittable && $0.frame.minX >= window.minX && $0.frame.maxX <= window.maxX
            }
        }, object: app)
        XCTAssertEqual(XCTWaiter.wait(for: [landscape], timeout: 10), .completed)
        let photo = app.buttons["openZoom"]
        XCTAssertTrue(photo.isHittable)
        let visiblePhoto = photo.frame.intersection(app.scrollViews["receiveScroll"].frame)
        XCTAssertGreaterThanOrEqual(visiblePhoto.height, 80)
        app.buttons["copyImage"].tap()
        XCTAssertTrue(app.buttons["copyImage"].label.contains("تم النسخ"))
        capture("liquid-glass-landscape")
    }
    func testLegacyPresentationCopyAndZoom() {
        // Debug override exercises the old-OS presentation branch on the same
        // test image; it does not pretend the simulator is running an older OS.
        launch(["--ui-legacy"])
        app.buttons["copyImage"].tap()
        XCTAssertTrue(app.buttons["copyImage"].label.contains("تم النسخ"))
        capture("legacy-controls")
        app.buttons["openZoom"].tap()
        let canvas = app.scrollViews["zoomCanvas"]
        XCTAssertTrue(canvas.waitForExistence(timeout: 5))
        app.buttons["zoomIn"].tap(); wait(canvas, "value != '100 بالمئة'")
        app.buttons["zoomFit"].tap(); wait(canvas, "value == '100 بالمئة'")
        app.buttons["closeZoom"].tap()
        XCTAssertTrue(app.buttons["copyImage"].waitForExistence(timeout: 5))
    }
    func testNativeZoomPinchDoubleTapPanAndReversal() {
        launch(); app.buttons["openZoom"].tap()
        let canvas = app.scrollViews["zoomCanvas"]
        XCTAssertTrue(canvas.waitForExistence(timeout: 5))
        canvas.doubleTap(); wait(canvas, "value != '100 بالمئة'")
        canvas.swipeLeft(); canvas.swipeRight()
        app.buttons["zoomFit"].tap(); wait(canvas, "value == '100 بالمئة'")
        canvas.pinch(withScale: 1.5, velocity: 1)
        wait(canvas, "value != '100 بالمئة'")
        app.buttons["zoomIn"].tap(withNumberOfTaps: 3, numberOfTouches: 1)
        app.buttons["zoomOut"].tap(withNumberOfTaps: 3, numberOfTouches: 1)
        app.buttons["zoomFit"].tap(); wait(canvas, "value == '100 بالمئة'")
        capture("native-zoom-fit")
        app.buttons["closeZoom"].tap(); XCTAssertTrue(app.buttons["copyImage"].waitForExistence(timeout: 5))
    }
    func testEditorDragResizeUndoSaveAndCancel() {
        launch(); app.buttons["editImage"].tap()
        let canvas = app.otherElements["selectionCanvas"]
        XCTAssertTrue(canvas.waitForExistence(timeout: 5))
        // Full-image selection starts with the resize handle in its lower-right corner.
        let start = canvas.coordinate(withNormalizedOffset: CGVector(dx: 0.93, dy: 0.86))
        let end = canvas.coordinate(withNormalizedOffset: CGVector(dx: 0.65, dy: 0.6))
        let beforeResize = canvas.value as? String
        start.press(forDuration: 0.05, thenDragTo: end)
        XCTAssertNotEqual(canvas.value as? String, beforeResize)
        app.buttons["applyEdit"].tap()
        XCTAssertTrue(app.buttons["undoEdit"].isEnabled); app.buttons["undoEdit"].tap()
        XCTAssertFalse(app.buttons["saveEdit"].isEnabled)
        app.segmentedControls.buttons["تغطية"].tap()
        let moveStart = canvas.coordinate(withNormalizedOffset: CGVector(dx: 0.4, dy: 0.4))
        let moveEnd = canvas.coordinate(withNormalizedOffset: CGVector(dx: 0.25, dy: 0.32))
        let beforeMove = canvas.value as? String
        moveStart.press(forDuration: 0.05, thenDragTo: moveEnd)
        XCTAssertNotEqual(canvas.value as? String, beforeMove)
        let appliedSelection = canvas.value as? String
        app.buttons["applyEdit"].tap()
        XCTAssertEqual(canvas.value as? String, appliedSelection)
        capture("editor-redaction-draft")
        app.buttons["saveEdit"].tap()
        XCTAssertTrue(app.buttons["copyImage"].waitForExistence(timeout: 5))
        XCTAssertTrue(app.staticTexts["editedBadge"].exists)
        app.buttons["editImage"].tap(); app.buttons["cancelEdit"].tap()
        XCTAssertTrue(app.buttons["copyImage"].waitForExistence(timeout: 5))
    }
    func testLargestTextReducedMotionAndLandscape() {
        launch(["--ui-large", "--ui-reduced"])
        let copy = app.buttons["copyImage"]
        XCTAssertTrue(copy.isHittable); copy.tap(); XCTAssertTrue(copy.label.contains("تم النسخ"))
        capture("largest-text-solid-surface")
        XCUIDevice.shared.orientation = .landscapeLeft
        let landscape = XCTNSPredicateExpectation(predicate: NSPredicate { _, _ in
            let window = self.app.windows.firstMatch.frame
            let button = copy.frame
            return window.width > window.height && copy.isHittable && button.minX >= window.minX && button.maxX <= window.maxX
        }, object: app)
        XCTAssertEqual(XCTWaiter.wait(for: [landscape], timeout: 10), .completed)
        capture("landscape-largest-text")
        XCUIDevice.shared.orientation = .portrait
        app.scrollViews["receiveScroll"].swipeUp()
        XCTAssertTrue(copy.isHittable)
    }
    func testOCRShowsRealProgressAndResultSheet() {
        launch(); app.buttons["extractText"].tap()
        let editor = app.textViews["recognizedTextEditor"]
        XCTAssertTrue(editor.waitForExistence(timeout: 20))
        XCTAssertTrue(editor.isHittable)
        capture("local-text-review")
        app.buttons["إغلاق"].tap()
        XCTAssertTrue(app.buttons["copyImage"].waitForExistence(timeout: 5))
    }
}
