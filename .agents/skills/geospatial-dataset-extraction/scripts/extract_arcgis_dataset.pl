#!/usr/bin/env perl
#===============================================================================
# Generic ArcGIS FeatureServer Layer Extractor
# Downloads any ArcGIS FeatureServer layer with automated pagination,
# server-side reprojection to WGS84 (EPSG:4326), and dual GeoJSON/CSV export.
#
# Usage:
#   perl extract_arcgis_dataset.pl \
#     --url "https://services.arcgis.com/.../FeatureServer/0" \
#     --where "1=1" \
#     --out-prefix "my_dataset" \
#     [--chunk-size 2000]
#===============================================================================

use strict;
use warnings;
use Getopt::Long;
use JSON::PP;

my $layer_url   = "";
my $where_clause = "1=1";
my $out_prefix  = "dataset";
my $chunk_size  = 0;
my $help        = 0;

GetOptions(
    "url=s"        => \$layer_url,
    "where=s"      => \$where_clause,
    "out-prefix=s" => \$out_prefix,
    "chunk-size=i" => \$chunk_size,
    "help"         => \$help
) or die "Error in command line arguments\n";

if ($help || !$layer_url) {
    print <<"HELP";
Usage:
  perl extract_arcgis_dataset.pl --url <FeatureServer/LayerURL> [options]

Options:
  --url <string>         Full URL to ArcGIS FeatureServer layer (e.g. .../FeatureServer/0)
  --where <string>       SQL WHERE filter (default: "1=1")
  --out-prefix <string>  Output file prefix (default: "dataset")
  --chunk-size <int>     Override server max batch size (default: auto-detected)
  --help                 Show this help message
HELP
    exit 0;
}

# Ensure base URL points to query endpoint
$layer_url =~ s/\/query\/?$//;
my $query_url = "$layer_url/query";

print "=== ArcGIS Generic Geospatial Dataset Extractor ===\n";
print "Target Service: $layer_url\n";
print "Filter Query:   $where_clause\n";

# 1. Probe layer metadata
print "\n[1/5] Inspecting layer metadata...\n";
my $meta_json = `curl -s "$layer_url?f=json"`;
my $meta = eval { decode_json($meta_json) };
if ($@ || !$meta || $meta->{error}) {
    my $err_msg = $meta->{error}{message} // $@;
    die "Failed to retrieve layer metadata: $err_msg\n";
}

my $layer_name = $meta->{name} // "Features";
my $max_records = $chunk_size || $meta->{maxRecordCount} || 1000;
my $oid_field = $meta->{objectIdFieldName} // "OBJECTID";
print "  Layer Name:       $layer_name\n";
print "  Max Batch Size:   $max_records\n";
print "  OID Field:        $oid_field\n";

# 2. Pre-flight count query
print "\n[2/5] Querying total record count matching filter...\n";
my $encoded_where = url_encode($where_clause);
my $count_json = `curl -s "$query_url?where=$encoded_where&returnCountOnly=true&f=json"`;
my $count_data = eval { decode_json($count_json) };
my $total_records = $count_data->{count} // 0;

print "  Total matching records: $total_records\n";
if ($total_records == 0) {
    print "No records found matching filter. Exiting.\n";
    exit 0;
}

# 3. Paginated batch extraction
print "\n[3/5] Downloading records in batches of $max_records with WGS84 reprojection...\n";
my @all_features = ();
my $offset = 0;
my $batch_num = 1;

while ($offset < $total_records) {
    my $batch_url = "$query_url?where=$encoded_where&outFields=*&outSR=4326&orderByFields=$oid_field+ASC&resultOffset=$offset&resultRecordCount=$max_records&f=geojson";
    my $resp = `curl -s "$batch_url"`;
    
    my $batch_data = eval { decode_json($resp) };
    if ($@ || !$batch_data || !$batch_data->{features}) {
        die "Error fetching batch at offset $offset: $@\n";
    }
    
    my $batch_count = scalar(@{$batch_data->{features}});
    push @all_features, @{$batch_data->{features}};
    
    printf("  Batch %3d: fetched %5d features (offset %6d / %6d)\n", $batch_num, $batch_count, $offset, $total_records);
    
    last if $batch_count == 0;
    $offset += $batch_count;
    $batch_num++;
}

my $actual_total = scalar(@all_features);
print "Successfully collected $actual_total features.\n";

# 4. Export GeoJSON
my $geojson_path = "${out_prefix}.geojson";
print "\n[4/5] Writing GeoJSON to $geojson_path...\n";
my $fc = {
    type => "FeatureCollection",
    name => $layer_name,
    crs => {
        type => "name",
        properties => { name => "urn:ogc:def:crs:OGC:1.3:CRS84" }
    },
    features => \@all_features
};

open my $gh, '>', $geojson_path or die "Cannot open $geojson_path: $!";
print $gh encode_json($fc);
close $gh;
printf("  GeoJSON saved: %s (%.2f MB)\n", $geojson_path, (-s $geojson_path) / (1024 * 1024));

# 5. Export Tabular CSV
my $csv_path = "${out_prefix}.csv";
print "\n[5/5] Flattening attributes and coordinates to CSV ($csv_path)...\n";

# Determine all distinct field names from properties
my %field_set = ();
for my $f (@all_features) {
    for my $k (keys %{$f->{properties} // {}}) {
        $field_set{$k} = 1;
    }
}
my @field_names = sort keys %field_set;

open my $ch, '>', $csv_path or die "Cannot open $csv_path: $!";
# Header
print $ch join(",", @field_names, "longitude", "latitude") . "\n";

for my $f (@all_features) {
    my $p = $f->{properties} // {};
    my $g = $f->{geometry} // {};
    my ($lon, $lat) = ("", "");
    if ($g->{coordinates} && ref($g->{coordinates}) eq 'ARRAY') {
        $lon = $g->{coordinates}[0] // "";
        $lat = $g->{coordinates}[1] // "";
    }
    
    my @row = ();
    for my $col (@field_names) {
        my $val = $p->{$col} // "";
        push @row, escape_csv($val);
    }
    push @row, ($lon, $lat);
    print $ch join(",", @row) . "\n";
}
close $ch;
printf("  CSV saved: %s (%.2f MB)\n", $csv_path, (-s $csv_path) / (1024 * 1024));

print "\nExtraction pipeline complete!\n";

sub url_encode {
    my ($str) = @_;
    $str =~ s/([^A-Za-z0-9\-_.~])/sprintf("%%%02X", ord($1))/ge;
    return $str;
}

sub escape_csv {
    my ($val) = @_;
    $val =~ s/^\s+|\s+$//g;
    if ($val =~ /[",\n\r]/) {
        $val =~ s/"/""/g;
        $val = qq("$val");
    }
    return $val;
}
