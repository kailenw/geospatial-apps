import Foundation
import SwiftUI
import CoreLocation
import MapKit

class GISWorkspaceModel: ObservableObject {
    @Published var layers: [GISLayer] = []
    @Published var selectedFeature: GeoJSONFeature? = nil
    @Published var mapRegion = MapCameraPosition.region(
        MKCoordinateRegion(
            center: CLLocationCoordinate2D(latitude: 36.9741, longitude: -122.0308), // Santa Cruz default
            span: MKCoordinateSpan(latitudeDelta: 0.05, longitudeDelta: 0.05)
        )
    )
    
    func loadGeoJSON(url: URL) {
        do {
            let data = try Data(contentsOf: url)
            let decoder = JSONDecoder()
            let collection = try decoder.decode(GeoJSONFeatureCollection.self, from: data)
            
            let layerName = url.deletingPathExtension().lastPathComponent
            let newLayer = GISLayer(name: layerName, features: collection.features, color: CGColor(red: 0, green: 0.5, blue: 1.0, alpha: 1.0))
            DispatchQueue.main.async {
                self.layers.append(newLayer)
            }
        } catch {
            print("Failed to load GeoJSON: \(error)")
        }
    }
}
