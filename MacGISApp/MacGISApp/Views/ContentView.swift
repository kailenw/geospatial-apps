import SwiftUI
import MapKit

struct ContentView: View {
    @EnvironmentObject var gisModel: GISWorkspaceModel
    @State private var columnVisibility = NavigationSplitViewVisibility.all
    
    var body: some View {
        NavigationSplitView(columnVisibility: $columnVisibility) {
            // Sidebar: Layers & File Loading
            List {
                Section("GIS Layers") {
                    ForEach($gisModel.layers) { $layer in
                        HStack {
                            Toggle(layer.name, isOn: $layer.isVisible)
                            Spacer()
                            Text("\(layer.features.count) feats")
                                .font(.caption)
                                .foregroundColor(.secondary)
                        }
                    }
                }
                
                Section("Actions") {
                    Button("Open GeoJSON / GPX...") {
                        openFilePanel()
                    }
                }
            }
            .navigationSplitViewColumnWidth(min: 220, ideal: 260)
        } detail: {
            // Main Content: Map View & Attribute Inspector
            HSplitView {
                Map(position: $gisModel.mapRegion) {
                    ForEach(gisModel.layers.filter { $0.isVisible }) { layer in
                        ForEach(layer.features) { feature in
                            if case .point(let coords) = feature.geometry, coords.count >= 2 {
                                Marker(
                                    feature.properties?["name"]?.stringValue ?? "Feature",
                                    coordinate: CLLocationCoordinate2D(latitude: coords[1], longitude: coords[0])
                                )
                                .tint(.blue)
                            }
                        }
                    }
                }
                .mapControls {
                    MapCompass()
                    MapScaleView()
                    MapZoomToggle()
                }
                .frame(minWidth: 400, maxWidth: .infinity, maxHeight: .infinity)
                
                // Inspector Panel for Selected Feature Attributes
                if let feature = gisModel.selectedFeature {
                    VStack(alignment: .leading, spacing: 12) {
                        Text("Feature Inspector")
                            .font(.headline)
                        Divider()
                        List {
                            if let props = feature.properties {
                                ForEach(Array(props.keys.sorted()), id: \.self) { key in
                                    HStack {
                                        Text(key).bold()
                                        Spacer()
                                        Text(props[key]?.stringValue ?? "")
                                            .foregroundColor(.secondary)
                                    }
                                }
                            } else {
                                Text("No attributes available.")
                                    .foregroundColor(.secondary)
                            }
                        }
                    }
                    .frame(width: 300)
                    .padding()
                }
            }
        }
    }
    
    private func openFilePanel() {
        let panel = NSOpenPanel()
        panel.allowedContentTypes = [.json, .init(filenameExtension: "geojson")!, .init(filenameExtension: "gpx")!]
        panel.allowsMultipleSelection = false
        panel.canChooseDirectories = false
        
        if panel.runModal() == .OK, let url = panel.url {
            gisModel.loadGeoJSON(url: url)
        }
    }
}
