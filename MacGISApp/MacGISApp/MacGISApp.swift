import SwiftUI

@main
struct MacGISApp: App {
    @StateObject private var gisModel = GISWorkspaceModel()

    var body: some Scene {
        WindowGroup {
            ContentView()
                .environmentObject(gisModel)
                .frame(minWidth: 900, minHeight: 600)
        }
        .windowResizability(.contentSize)
    }
}
