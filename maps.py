"""
maps.py - live map (Leaflet + OpenStreetMap, no API key) and an offline schematic.

The moving vehicle is animated in the browser, so the map does not need to be
redrawn every second. Python only passes how far along the route the vehicle is
when the page is drawn.
"""
from __future__ import annotations

import json
import time

import geo

COLORS = {"live": "#22c55e", "outage": "#f97316", "faulty": "#ef4444"}


def payload(hub, alert=None):
    g = hub.app.grid
    live = g.dfs_live()
    nodes = []
    for n in g.nodes.values():
        st = "faulty" if n.faulty else ("live" if n.id in live else "outage")
        lat, lon = geo.POS[n.id]
        nodes.append({"id": n.id, "name": n.name, "lat": lat, "lon": lon, "color": COLORS[st],
                      "customers": n.customers, "priority": n.priority, "state": st})
    edges = []
    for e in g.edges:
        if e.faulty:
            color, w, dash = "#dc2626", 6, ""
        elif e.tie and e.closed:
            color, w, dash = "#2563eb", 5, ""
        elif e.tie:
            color, w, dash = "#9ca3af", 3, "8 8"
        elif not e.closed:
            color, w, dash = "#9ca3af", 3, "2 8"
        else:
            color, w, dash = "#374151", 3, ""
        edges.append({"label": e.label(), "coords": [list(geo.POS[e.a]), list(geo.POS[e.b])],
                      "color": color, "weight": w, "dash": dash})
    out = {"nodes": nodes, "edges": edges, "depot": list(geo.POS[geo.DEPOT_ID]),
           "fault": None, "route": None, "vehicle": None, "title": ""}
    if alert:
        out["title"] = f"{alert['id']}  {alert['where']}"
        out["fault"] = {"lat": alert["location"][0], "lon": alert["location"][1], "label": alert["where"]}
        d = alert["dispatch"]
        if d:
            elapsed = min(time.time() - d["start_ts"], d["real_total_s"])
            done = alert["status"] in ("ARRIVED", "RESOLVED")
            out["route"] = {"points": [list(p) for p in d["points"]], "cum": d["cum"],
                            "planned": False}
            out["vehicle"] = {"elapsed_ms": (d["real_total_s"] if done else elapsed) * 1000.0,
                              "total_ms": d["real_total_s"] * 1000.0,
                              "drive_min": d["drive_min"], "done": done,
                              "crew": alert["crew"], "scale": d["scale"]}
        else:
            plan = hub.plan(alert)
            out["route"] = {"points": [list(p) for p in plan["points"]], "cum": plan["cum"],
                            "planned": True}
    return out


# ---------------------------------------------------------------------------
# Leaflet street map
# ---------------------------------------------------------------------------
def leaflet_html(p, height=470):
    data = json.dumps(p)
    return """<!DOCTYPE html><html><head><meta charset="utf-8"/>
<link rel="stylesheet" href="https://cdnjs.cloudflare.com/ajax/libs/leaflet/1.9.4/leaflet.css"/>
<script src="https://cdnjs.cloudflare.com/ajax/libs/leaflet/1.9.4/leaflet.js"></script>
<style>html,body{margin:0;height:100%%;font-family:Arial,sans-serif}
#map{height:%dpx;border-radius:10px;background:#e5e7eb}
#hud{position:absolute;z-index:999;top:10px;right:10px;background:rgba(255,255,255,.95);
padding:8px 12px;border-radius:8px;font-size:13px;box-shadow:0 1px 6px rgba(0,0,0,.3);line-height:1.5}
#legend{position:absolute;z-index:999;bottom:10px;left:10px;background:rgba(255,255,255,.92);
padding:6px 10px;border-radius:8px;font-size:12px;box-shadow:0 1px 6px rgba(0,0,0,.25)}
.dot{display:inline-block;width:10px;height:10px;border-radius:50%%;margin:0 4px 0 8px}
.lbl{font-weight:bold;font-size:11px}</style></head><body>
<div id="map"></div><div id="hud"></div>
<div id="legend"><span class="dot" style="background:#22c55e;margin-left:0"></span>live
<span class="dot" style="background:#f97316"></span>outage
<span class="dot" style="background:#ef4444"></span>faulty
<span class="dot" style="background:#2563eb"></span>closed tie</div>
<script>
var P=%s;
if(typeof L==='undefined'){document.getElementById('map').innerHTML=
'<div style="padding:30px;color:#374151">Street map needs internet (Leaflet + OpenStreetMap). Use the Schematic tab offline.</div>';}
else{
var map=L.map('map',{zoomControl:true});
L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png',{maxZoom:19,
attribution:'&copy; OpenStreetMap contributors'}).addTo(map);
var all=[];
P.edges.forEach(function(e){L.polyline(e.coords,{color:e.color,weight:e.weight,dashArray:e.dash||null,opacity:.9}).addTo(map).bindTooltip(e.label);all=all.concat(e.coords);});
P.nodes.forEach(function(n){var m=L.circleMarker([n.lat,n.lon],{radius:n.customers>0?10:8,color:'#111827',weight:2,fillColor:n.color,fillOpacity:1}).addTo(map);
m.bindTooltip(n.id+(n.priority?' (hospital)':''),{permanent:true,direction:'top',className:'lbl'});
m.bindPopup('<b>'+n.name+'</b><br>'+n.customers+' customers<br>'+n.state);});
L.marker(P.depot,{icon:L.divIcon({html:'<div style="font-size:24px">&#127970;</div>',className:'',iconSize:[26,26]})}).addTo(map).bindTooltip('Repair depot');all.push(P.depot);
if(P.fault){L.marker([P.fault.lat,P.fault.lon],{icon:L.divIcon({html:'<div style="font-size:28px">&#9889;</div>',className:'',iconSize:[30,30]})}).addTo(map).bindTooltip('Fault: '+P.fault.label);all.push([P.fault.lat,P.fault.lon]);}
var hud=document.getElementById('hud');hud.innerHTML=P.title?('<b>'+P.title+'</b>'):'Grid overview';
if(P.route){L.polyline(P.route.points,{color:'#7c3aed',weight:5,opacity:.85,dashArray:P.route.planned?'10 8':null}).addTo(map);
if(P.route.planned){hud.innerHTML+='<br>Planned crew route (Dijkstra): '+P.route.cum[P.route.cum.length-1].toFixed(1)+' km';}}
if(P.vehicle&&P.route){
var pts=P.route.points,cum=P.route.cum,tot=cum[cum.length-1];
function at(f){f=Math.max(0,Math.min(1,f));var t=f*tot;for(var i=1;i<pts.length;i++){if(cum[i]>=t){var s=cum[i]-cum[i-1],k=s===0?0:(t-cum[i-1])/s;return [pts[i-1][0]+k*(pts[i][0]-pts[i-1][0]),pts[i-1][1]+k*(pts[i][1]-pts[i-1][1])];}}return pts[pts.length-1];}
var car=L.marker(at(0),{icon:L.divIcon({html:'<div style="font-size:30px">&#128666;</div>',className:'',iconSize:[34,34],iconAnchor:[17,17]}),zIndexOffset:1000}).addTo(map).bindTooltip(P.vehicle.crew,{permanent:true,direction:'right',className:'lbl'});
var t0=performance.now();
function frame(){var el=P.vehicle.elapsed_ms+(performance.now()-t0);if(P.vehicle.done)el=P.vehicle.total_ms;
var f=Math.min(1,el/P.vehicle.total_ms);car.setLatLng(at(f));
var left=(1-f)*P.vehicle.drive_min;
hud.innerHTML='<b>'+P.title+'</b><br>'+P.vehicle.crew+': '+(f>=1?'<span style="color:#15803d"><b>arrived at fault</b></span>':'ETA '+Math.ceil(left)+' min (simulated)<br>'+(f*tot).toFixed(1)+' / '+tot.toFixed(1)+' km');
if(f<1)requestAnimationFrame(frame);}
frame();}
map.fitBounds(all,{padding:[40,40]});}
</script></body></html>""" % (height, data)


# ---------------------------------------------------------------------------
# Offline SVG schematic (no internet, no JavaScript)
# ---------------------------------------------------------------------------
def schematic_svg(p, width=860, height=470):
    lats = [n["lat"] for n in p["nodes"]] + [p["depot"][0]]
    lons = [n["lon"] for n in p["nodes"]] + [p["depot"][1]]
    pad = 55
    la0, la1, lo0, lo1 = min(lats), max(lats), min(lons), max(lons)

    def xy(lat, lon):
        x = pad + (lon - lo0) / (lo1 - lo0) * (width - 2 * pad)
        y = height - pad - (lat - la0) / (la1 - la0) * (height - 2 * pad)
        return x, y

    o = [f'<svg xmlns="http://www.w3.org/2000/svg" width="100%" viewBox="0 0 {width} {height}" '
         f'style="background:#f8fafc;border-radius:10px;font-family:Arial,sans-serif">']
    for e in p["edges"]:
        (x1, y1), (x2, y2) = xy(*e["coords"][0]), xy(*e["coords"][1])
        dash = f' stroke-dasharray="{e["dash"]}"' if e["dash"] else ""
        o.append(f'<line x1="{x1:.0f}" y1="{y1:.0f}" x2="{x2:.0f}" y2="{y2:.0f}" stroke="{e["color"]}" '
                 f'stroke-width="{e["weight"]}"{dash} stroke-linecap="round"/>')
    if p["route"]:
        pts = [xy(*q) for q in p["route"]["points"]]
        d = "M" + " L".join(f"{x:.1f},{y:.1f}" for x, y in pts)
        dash = ' stroke-dasharray="10 8"' if p["route"]["planned"] else ""
        o.append(f'<path d="{d}" fill="none" stroke="#7c3aed" stroke-width="5" opacity=".8"{dash}/>')
    for n in p["nodes"]:
        x, y = xy(n["lat"], n["lon"])
        o.append(f'<circle cx="{x:.0f}" cy="{y:.0f}" r="{14 if n["customers"] else 11}" fill="{n["color"]}" '
                 f'stroke="#111827" stroke-width="2"/>')
        tag = n["id"] + (" +" if n["priority"] else "")
        o.append(f'<text x="{x:.0f}" y="{y - 20:.0f}" text-anchor="middle" font-size="13" font-weight="bold" '
                 f'fill="#111827">{tag}</text>')
        if n["customers"]:
            o.append(f'<text x="{x:.0f}" y="{y + 28:.0f}" text-anchor="middle" font-size="11" '
                     f'fill="#4b5563">{n["customers"]} cust</text>')
    dx, dy = xy(*p["depot"])
    o.append(f'<rect x="{dx - 11:.0f}" y="{dy - 11:.0f}" width="22" height="22" fill="#7c3aed" stroke="#111827" stroke-width="2"/>')
    o.append(f'<text x="{dx:.0f}" y="{dy - 18:.0f}" text-anchor="middle" font-size="12" font-weight="bold" fill="#5b21b6">DEPOT</text>')
    if p["fault"]:
        fx, fy = xy(p["fault"]["lat"], p["fault"]["lon"])
        o.append(f'<text x="{fx:.0f}" y="{fy + 8:.0f}" text-anchor="middle" font-size="26">&#9889;</text>')
    v = p["vehicle"]
    if v and p["route"]:
        pts = [xy(*q) for q in p["route"]["points"]]
        d = "M" + " L".join(f"{x:.1f},{y:.1f}" for x, y in pts)
        if v["done"]:
            x, y = pts[-1]
            o.append(f'<text x="{x:.0f}" y="{y + 10:.0f}" text-anchor="middle" font-size="28">&#128666;</text>')
        else:
            dur = v["total_ms"] / 1000.0
            begin = -(v["elapsed_ms"] / 1000.0)
            o.append(f'<g><text font-size="28" text-anchor="middle" dy="10">&#128666;'
                     f'<animateMotion path="{d}" dur="{dur:.2f}s" begin="{begin:.2f}s" fill="freeze" '
                     f'repeatCount="1"/></text></g>')
    if p["title"]:
        o.append(f'<text x="14" y="24" font-size="14" font-weight="bold" fill="#111827">{p["title"]}</text>')
    o.append('<text x="14" y="%d" font-size="11" fill="#6b7280">green live  orange outage  red faulty  '
             'blue closed tie  grey dashed open tie  purple crew route</text>' % (height - 12))
    o.append("</svg>")
    return "".join(o)
