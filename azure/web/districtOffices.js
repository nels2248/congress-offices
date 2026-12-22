// wwwroot/js/districtOffices.js
// Adds a "District offices" layer to your existing Leaflet map.
//
// In Map.cshtml, after the script that creates your map (assumed to be a variable named `map`):
//   <script src="~/js/districtOffices.js" asp-append-version="true"></script>
//   <script>addDistrictOffices(map);</script>

function addDistrictOffices(map, layerControl) {
    const colors = { Democrat: '#2a62c9', Republican: '#c8322b', Independent: '#7b4fb3' };
    const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
    const layer = L.layerGroup();

    fetch('?handler=DistrictOffices')
        .then(r => { if (!r.ok) throw new Error(r.status); return r.json(); })
        .then(offices => {
            for (const o of offices) {
                const seat = o.chamber === 'Senate' ? `Senator, ${o.state}`
                    : `Rep., ${o.state}-${o.district === 0 ? 'At-large' : o.district}`;
                const street = [o.building, o.address, o.suite].filter(Boolean).map(esc).join('<br>');
                L.circleMarker([o.latitude, o.longitude], {
                    radius: 6, weight: 1, color: '#fff', fillOpacity: 0.9,
                    fillColor: colors[o.party] || '#666'
                })
                    .bindPopup(`<strong>${esc(o.fullName)}</strong><br>${esc(o.party)} &middot; ${esc(seat)}
                        <hr style="margin:6px 0">${street}<br>${esc(o.city)}, ${esc(o.state)} ${esc(o.zip)}
                        ${o.phone ? `<br>${esc(o.phone)}` : ''}`)
                    .addTo(layer);
            }
            layer.addTo(map);
            if (layerControl) layerControl.addOverlay(layer, `District offices (${offices.length})`);
        })
        .catch(err => console.error('District offices failed to load', err));

    return layer;
}
