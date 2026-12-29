# -*- coding: utf-8 -*-
"""ხაზოვანი შრიდან ბუფერების (დაცვის ზონების) აგება — სუფთა ლოგიკა.

სამი ტიპი, თითოეულში ცალკე ბუფერი ცალკე shapefile-ად. გამომავალი სახელი:
``<სახელი>_<N>.shp`` — N არის ამ სახელის ბოლო არსებული ინდექსის შემდეგი
(1, 2, 3…) სამიზნე საქაღალდეში.

ბუფერი მეტრებშია და გამოიყენება მხოლოდ UTM 37N/38N (EPSG:32637/32638); სხვა CRS-ს
(მათ შორის გეოგრაფიულ 4326-ს) მომხმარებლის თანხმობით გადავიყვანთ შრის
მდებარეობის შესაბამის ზონაში. აქ tkinter არაა.
UI: ``tools.line_buffer``.
"""

import os
import re

# ტიპი → [(მანძილი მეტრებში, გამომავალი სახელი), …]
BUFFER_TYPES = {
    "1": [(4, "gas_protection_zone_1"),
          (25, "gas_protection_zone_2"),
          (200, "gas_safety_zone_3"),
          (500, "gas_consultation_zone_4")],
    "2": [(4, "gas_protection_zone_1"),
          (10, "gas_protection_zone_2"),
          (500, "gas_consultation_zone_4")],
    "3": [(4, "gas_protection_zone_1"),
          (25, "gas_protection_zone_2"),
          (100, "gas_safety_zone_3")],
}


def next_index(folder, base):
    """შემდეგი ინდექსი ``base``-სთვის: ბოლო არსებული ``base_N``-ის შემდეგი.

    ინდექსი არ ივსება დარჩენილ „ხვრელებში“ (თუ _2 წაშლილია და _3 არსებობს,
    შემდეგი იქნება _4) — რომ ძველი ფაილის სახელი არასდროს გამოიყენო თავიდან."""
    pat = re.compile(re.escape(base) + r"_(\d+)\.shp$", re.IGNORECASE)
    n = 0
    try:
        for f in os.listdir(folder):
            m = pat.match(f)
            if m:
                n = max(n, int(m.group(1)))
    except OSError:
        pass
    return n + 1


def output_path(folder, base):
    return os.path.join(folder, "{}_{}.shp".format(base, next_index(folder, base)))


ALLOWED_EPSG = (32637, 32638)        # ვიყენებთ მხოლოდ WGS84 UTM 37N / 38N


def zone_epsg_for_lon(lon):
    """EPSG ზონის გრძედით: 42°E-მდე — 32637, მის შემდეგ — 32638."""
    return 32637 if lon < 42.0 else 32638


def _epsg_of(c):
    """pyproj CRS → EPSG კოდი; ESRI-სტილის WKT-ს (EPSG-ის გარეშე) ცნობს UTM ზონით."""
    epsg = c.to_epsg()
    if epsg is None and c.is_projected:
        try:
            if c.geodetic_crs.to_epsg() == 4326 and c.utm_zone in ("37N", "38N"):
                epsg = 32600 + int(c.utm_zone[:2])
        except Exception:                          # noqa: BLE001
            pass
    return epsg


def layer_center_lonlat(crs, bounds):
    """შრის ბოუნდინგ-ბოქსის ცენტრი (გრძედი, განედი), WGS84-ში."""
    import pyproj
    minx, miny, maxx, maxy = bounds
    cx, cy = (minx + maxx) / 2.0, (miny + maxy) / 2.0
    c = pyproj.CRS.from_user_input(crs)
    if c.is_geographic:
        return cx, cy
    return pyproj.Transformer.from_crs(c, 4326, always_xy=True).transform(cx, cy)


def plan_crs(crs, bounds):
    """რომელ CRS-ში ვაგებთ ბუფერს: აბრუნებს ``(epsg, საჭიროა_კონვერტაცია)``.

    - 32637 / 32638 → უცვლელი, კონვერტაცია არ სჭირდება;
    - სხვა ნებისმიერი (მათ შორის გეოგრაფიული 4326) → შრის მდებარეობის (გრძედის)
      შესაბამისი ზონა, კონვერტაცია საჭიროა — UI მომხმარებელს ჯერ ეკითხება;
    - CRS არ აქვს → ``ValueError`` (ზონას ვერ ვხვდებით, ვერაფერს ვივარაუდებთ)."""
    import pyproj
    if crs is None:
        raise ValueError("no_crs")
    c = pyproj.CRS.from_user_input(crs)
    epsg = _epsg_of(c)
    if epsg in ALLOWED_EPSG:
        return epsg, False
    lon, _lat = layer_center_lonlat(c, bounds)
    return zone_epsg_for_lon(lon), True


def build_buffer(geoms, distance):
    """ყველა ხაზის გაერთიანება და ერთიანი ბუფერი ``distance`` მეტრზე."""
    from shapely.ops import unary_union
    geoms = [g for g in geoms if g is not None and not g.is_empty]
    if not geoms:
        return None
    return unary_union(geoms).buffer(distance)


# ---------------------------------------------------------------------------
# GUI-ს გარეშე სამუშაო ფუნქციები (ორივე ინტერფეისისთვის: V2 გვერდი იყენებს)
# ---------------------------------------------------------------------------
class Cancelled(Exception):
    """მომხმარებელმა გააუქმა (ბუფერების აგებისას)."""


def scan_line_shapefiles(folder):
    """``{ფაილის სახელი: სრული გზა}`` — საქაღალდეში არსებული ხაზოვანი shapefile-ები."""
    from tools.platform_utils import files_with_suffix
    out = {}
    if not folder or not os.path.isdir(folder):
        return out
    import pyogrio
    for shp in files_with_suffix(folder, ".shp"):          # .SHP too (Linux is case-sensitive)
        try:
            gtype = str(pyogrio.read_info(shp).get("geometry_type") or "")
        except Exception:                          # noqa: BLE001 - წაუკითხავი ფაილი სხვას არ აჩერებს
            continue
        if "Line" in gtype:
            out[os.path.basename(shp)] = shp
    return out


def plan_layer(shp):
    """რა გვჭირდება ამ შრისთვის: ``{"epsg", "convert", "current", "zone"}``.

    ``ValueError("no_crs")`` — შრეს CRS არ აქვს (არაფერს ვივარაუდებთ)."""
    import pyogrio
    import pyproj
    info = pyogrio.read_info(shp)
    crs = info.get("crs")
    epsg, convert = plan_crs(crs, info["total_bounds"])
    cur = ""
    if crs:
        c = pyproj.CRS.from_user_input(crs)
        cur = "EPSG:{}".format(c.to_epsg()) if c.to_epsg() else c.name
    return {"epsg": epsg, "convert": convert, "current": cur, "zone": epsg - 32600}


def build_buffers(shp, out_dir, zones, target_epsg, log=None, progress=None, cancel=None):
    """ბუფერების აგება: ``zones`` = [(მანძილი_მ, სახელი), …]. აბრუნებს ``[(მანძილი, გზა), …]``.

    - წყარო არასოდეს იცვლება; ყოველი ბუფერი ახალ ფაილში იწერება (``output_path`` — ინდექსი იზრდება);
    - CRS-ის შეცვლა (თუ საჭიროა) ლოგში ჩანს; CRS-ის არქონა → ``ValueError("no_crs")``;
    - ``cancel()`` → ``Cancelled`` ზონებს შორის."""
    import geopandas as gpd

    log = log or (lambda _m: None)
    progress = progress or (lambda _i, _n: None)
    cancel = cancel or (lambda: False)
    gdf = gpd.read_file(shp)
    if gdf.crs is None:
        raise ValueError("no_crs")
    if gdf.crs.to_epsg() != target_epsg:
        from tools import crs_manager
        gdf, rep = crs_manager.reproject_gdf(gdf, target_epsg)
        log("reprojected {} -> EPSG:{}  ({}; accuracy {})".format(
            rep.original_crs.label(), target_epsg, rep.method, rep.accuracy or "n/a"))
        for w in rep.warnings:
            log("WARNING: " + w)
    geoms = [g for g in gdf.geometry if g is not None and not g.is_empty]
    if not geoms:
        raise ValueError("no_geom")
    written = []
    for i, (dist, name) in enumerate(zones, 1):
        if cancel():
            raise Cancelled()
        geom = build_buffer(geoms, dist)
        if cancel():                    # the buffer of a long line can take a while - check before writing
            raise Cancelled()
        path = output_path(out_dir, name)
        from tools.safe_output import staged_shapefile
        with staged_shapefile(path) as tmp:   # a failed write never leaves a half shapefile behind
            gpd.GeoDataFrame([{"Zone": name, "Dist_m": dist}], geometry=[geom], crs=gdf.crs).to_file(
                tmp, driver="ESRI Shapefile", encoding="utf-8")
        written.append((dist, path))
        log("{} m -> {}".format(dist, path))
        progress(i, len(zones))
    return written


# ---------------------------------------------------------------------------
# შერწყმა (Merge): ერთი ზონის რამდენიმე აგების გაერთიანება ერთ პოლიგონად
# ---------------------------------------------------------------------------
ZONE_NAMES = sorted({name for t in BUFFER_TYPES.values() for _d, name in t})
_BUILD_RE = re.compile(r"^(?P<zone>.+)_(?P<n>\d+)\.shp$", re.IGNORECASE)


class MergeError(ValueError):
    """Why a merge was refused. ``code``: need_two | crs | zone | geometry (``detail`` = readable specifics)."""

    def __init__(self, code, detail=""):
        super().__init__("{}: {}".format(code, detail) if detail else code)
        self.code, self.detail = code, detail


def list_zone_builds(folder):
    """``{zone: [(N, path), ...]}`` - the buffer files ``<zone>_<N>.shp`` of every known zone in ``folder``, sorted
    by N. Merged results (``<zone>_merged_<N>.shp``) are not builds and are not listed."""
    out = {}
    try:
        names = sorted(os.listdir(folder))
    except OSError:
        return out
    for zone in ZONE_NAMES:
        pat = re.compile(re.escape(zone) + r"_(\d+)\.shp$", re.IGNORECASE)
        for f in names:
            m = pat.match(f)
            if m:
                out.setdefault(zone, []).append((int(m.group(1)), os.path.join(folder, f)))
        if zone in out:
            out[zone].sort()
    return out


class MergeResult:
    def __init__(self, path, zone, dist, parts, area_sum, area_union):
        self.path, self.zone, self.dist, self.parts = path, zone, dist, parts
        self.area_sum, self.area_union = area_sum, area_union          # m2, or None for a geographic CRS


def merge_zone_builds(paths, out_dir, log=None):
    """Merge buffer files (several builds of a zone, or different zones such as the 25 m protection zone and the
    100 m safety zone) into ONE dissolved polygon feature in a NEW shapefile ``<zone>_merged_<N>.shp`` - no inner
    boundaries are left. The sources are never changed, an existing file is never overwritten.

    Like ArcGIS "Merge" with one feature preserved: the result carries the attributes (Zone, Dist_m) of the zone
    with the SMALLEST distance (the first of them in the given order), and is named after it. Refused
    (``MergeError``) when fewer than two files are given, the files are in different CRS, lack Zone / Dist_m, or a
    file has no polygon geometry."""
    import geopandas as gpd
    from shapely.geometry import MultiPolygon, Polygon
    from shapely.ops import unary_union

    log = log or (lambda _m: None)
    if len(paths) < 2:
        raise MergeError("need_two")
    frames = []
    for p in paths:
        g = gpd.read_file(p)
        if g.crs is None:
            raise MergeError("crs", "{}: no CRS".format(os.path.basename(p)))
        frames.append((p, g))
    crs_of = {os.path.basename(p): (_epsg_of(g.crs) or g.crs.name) for p, g in frames}
    if len(set(crs_of.values())) != 1:
        raise MergeError("crs", ", ".join("{} = {}".format(k, v) for k, v in crs_of.items()))
    keys = []
    for p, g in frames:
        if "Zone" not in g or "Dist_m" not in g or not len(g):
            raise MergeError("zone", "{}: no Zone / Dist_m".format(os.path.basename(p)))
        keys += [(str(z), int(d)) for z, d in zip(g["Zone"], g["Dist_m"])]
    zone, dist = min(keys, key=lambda k: k[1])          # min() keeps the first one of equal distances
    if len(set(keys)) > 1:
        log("merging different zones: {} - the result is {} ({} m)".format(
            ", ".join("{} ({} m)".format(z, d) for z, d in dict.fromkeys(keys)), zone, dist))
    geoms = []
    for p, g in frames:
        for geom in g.geometry:
            if geom is None or geom.is_empty:
                continue
            if not isinstance(geom, (Polygon, MultiPolygon)):
                raise MergeError("geometry", "{}: {}".format(os.path.basename(p), geom.geom_type))
            geoms.append(geom)
    if not geoms:
        raise MergeError("geometry", "no polygons")
    union = unary_union(geoms)
    crs = frames[0][1].crs
    area_sum = area_union = None
    if crs.is_projected:
        area_sum, area_union = sum(g.area for g in geoms), union.area
    path = os.path.join(out_dir, "{}_merged_{}.shp".format(zone, next_index(out_dir, zone + "_merged")))
    from tools.safe_output import staged_shapefile
    with staged_shapefile(path) as tmp:
        gpd.GeoDataFrame([{"Zone": zone, "Dist_m": dist}], geometry=[union], crs=crs).to_file(
            tmp, driver="ESRI Shapefile", encoding="utf-8")
    log("merged {} files -> {}".format(len(paths), path))
    if area_sum is not None:
        log("area: sum of the parts {:.1f} m2, merged {:.1f} m2 (overlap {:.1f} m2)".format(
            area_sum, area_union, area_sum - area_union))
    return MergeResult(path, zone, dist, len(paths), area_sum, area_union)


def _built_distance(path):
    """Dist_m stored in a buffer file; None if it cannot be told (the merge itself then reports the problem)."""
    import geopandas as gpd
    try:
        return int(gpd.read_file(path)["Dist_m"].iloc[0])
    except Exception:                                   # noqa: BLE001
        return None


def merge_with_previous(written, out_dir, log=None):
    """After a build: every NEW buffer file that has earlier builds of the same zone in ``out_dir`` is merged with
    them (new file ``<zone>_merged_<N>.shp``). Problems are logged, never raised - the buffers are already written.
    -> [MergeResult, ...]"""
    log = log or (lambda _m: None)
    builds = list_zone_builds(out_dir)
    results = []
    for _dist, path in written:
        m = _BUILD_RE.match(os.path.basename(path))
        if not m:
            continue
        zone, n = m.group("zone"), int(m.group("n"))
        earlier = []
        for k, p in builds.get(zone, []):
            if k < n:
                if _built_distance(p) in (None, int(_dist)):
                    earlier.append(p)
                else:                                   # type 1 and type 2 use one name for 25 m and 10 m
                    log("{}: left out - it was built with a different distance".format(os.path.basename(p)))
        if not earlier:
            log("{}: no earlier build of this zone - nothing to merge".format(zone))
            continue
        try:
            results.append(merge_zone_builds(earlier + [path], out_dir, log))
        except MergeError as e:
            log("WARNING: {} not merged ({})".format(zone, e))
    return results
