#!/usr/bin/env perl
use strict;
use warnings;
use JSON::PP;

my $base_url = "https://services5.arcgis.com/RjgxPpXv8MHiv19f/arcgis/rest/services/Addresses/FeatureServer/1/query";
my $chunk_size = 2000;

print "=== City of Santa Cruz Address Dataset Downloader ===\n";

# 1. Fetch total counts
my $count_json = `curl -s "$base_url?where=SCCityLMT%3D%27Yes%27&returnCountOnly=true&f=json"`;
my $count_obj = decode_json($count_json);
my $city_total = $count_obj->{count} || 0;

my $all_count_json = `curl -s "$base_url?where=1%3D1&returnCountOnly=true&f=json"`;
my $all_count_obj = decode_json($all_count_json);
my $grand_total = $all_count_obj->{count} || 0;

print "Total addresses within City Limits (SCCityLMT = 'Yes'): $city_total\n";
print "Total addresses in City GIS database (including sphere of influence): $grand_total\n\n";

# 2. Download City of Santa Cruz Addresses (SCCityLMT = 'Yes')
print "Downloading $city_total city-limit addresses in batches of $chunk_size...\n";

my @all_features = ();
my $offset = 0;
my $batch_num = 1;

while ($offset < $city_total) {
    my $url = "$base_url?where=SCCityLMT%3D%27Yes%27&outFields=*&outSR=4326&orderByFields=OBJECTID+ASC&resultOffset=$offset&resultRecordCount=$chunk_size&f=geojson";
    my $raw = `curl -s "$url"`;
    
    my $data;
    eval {
        $data = decode_json($raw);
    };
    if ($@ or !$data || !$data->{features}) {
        die "Error fetching batch at offset $offset: $@\n";
    }
    
    my $batch_count = scalar(@{$data->{features}});
    push @all_features, @{$data->{features}};
    print sprintf("  Batch %2d: fetched %4d features (offset %5d / %5d)\n", $batch_num, $batch_count, $offset, $city_total);
    
    last if $batch_count == 0;
    $offset += $batch_count;
    $batch_num++;
}

print "Total features successfully collected: " . scalar(@all_features) . "\n";

# 3. Write GeoJSON
my $geojson_file = "santa_cruz_addresses.geojson";
print "Writing GeoJSON to $geojson_file...\n";

my $geojson_obj = {
    type => "FeatureCollection",
    name => "Santa_Cruz_City_Addresses",
    crs => {
        type => "name",
        properties => {
            name => "urn:ogc:def:crs:OGC:1.3:CRS84"
        }
    },
    features => \@all_features
};

open my $gh, '>', $geojson_file or die "Cannot open $geojson_file: $!";
print $gh encode_json($geojson_obj);
close $gh;
print "GeoJSON file saved: $geojson_file (" . (-s $geojson_file) . " bytes)\n";

# 4. Write CSV
my $csv_file = "santa_cruz_addresses.csv";
print "Writing CSV to $csv_file...\n";

open my $ch, '>', $csv_file or die "Cannot open $csv_file: $!";
print $ch "objectid,address,street_number,street_name,street_suffix,unit,no_mail,zip5,zip4,apn,apn_no_dash,full_address_site2,city_limit,eplunid,longitude,latitude\n";

for my $f (@all_features) {
    my $p = $f->{properties};
    my $g = $f->{geometry};
    
    my $lon = ($g && $g->{coordinates}) ? $g->{coordinates}[0] : "";
    my $lat = ($g && $g->{coordinates}) ? $g->{coordinates}[1] : "";
    
    my @row = (
        $p->{OBJECTID} // "",
        clean_csv($p->{Address} // ""),
        clean_csv($p->{STNUM} // ""),
        clean_csv($p->{STNAME} // ""),
        clean_csv($p->{STSUFFIX} // ""),
        clean_csv($p->{APT} // ""),
        clean_csv($p->{NOMAIL} // ""),
        clean_csv($p->{ZIP5} // ""),
        clean_csv($p->{ZIP4} // ""),
        clean_csv($p->{APN} // ""),
        clean_csv($p->{APNNODASH} // ""),
        clean_csv($p->{SiteAdd2} // ""),
        clean_csv($p->{SCCityLMT} // ""),
        clean_csv($p->{EPLUNID} // ""),
        $lon,
        $lat
    );
    print $ch join(",", @row) . "\n";
}
close $ch;
print "CSV file saved: $csv_file (" . (-s $csv_file) . " bytes)\n";

print "\nDownload and conversion complete!\n";

sub clean_csv {
    my ($val) = @_;
    $val =~ s/^\s+|\s+$//g;
    if ($val =~ /[",\n]/) {
        $val =~ s/"/""/g;
        $val = qq("$val");
    }
    return $val;
}
