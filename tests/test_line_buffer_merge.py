# -*- coding: utf-8 -*-
"""Line buffers: merging the builds of ONE zone into a single polygon (real shapefiles, exact geometry checks)."""
import hashlib
import os

import pytest

gpd = pytest.importorskip("geopandas")                  # the light CI job has no geopandas
from shapely.geometry import LineString, Point  # noqa: E402
from shapely.ops import unary_union  # noqa: E402

from tools import line_buffer_core as core

PIPE = LineString([(500000, 4650000), (500400, 4650200), (500800, 4650400)])         # long pipeline
CROSS = LineString([(500390, 4650150), (500410, 4650250)])                           # short crossing line
Z1, Z2 = (4, "gas_protection_zone_1"), (25, "gas_protection_zone_2")


def _line_shp(path, geom, epsg=32638):
    gpd.GeoDataFrame({"id": [1]}, geometry=[geom], crs=epsg).to_file(str(path), driver="ESRI Shapefile")
    return str(path)


def _sha(folder):
    h = hashlib.sha256()
    for f in sorted(os.listdir(folder)):
        h.update(f.encode())
        h.update(open(os.path.join(folder, f), "rb").read())
    return h.hexdigest()


@pytest.fixture
def builds(tmp_path):
    """two real builds into one output folder: the pipeline (…_1) and the crossing (…_2), zones 4 m and 25 m."""
    src = tmp_path / "src"
    out = tmp_path / "out"
    src.mkdir()
    out.mkdir()
    a = _line_shp(src / "pipe.shp", PIPE)
    b = _line_shp(src / "cross.shp", CROSS)
    core.build_buffers(a, str(out), [Z1, Z2], 32638)
    core.build_buffers(b, str(out), [Z1, Z2], 32638)
    return str(out)


def test_scenario_has_the_expected_numbered_files(builds):
    got = core.list_zone_builds(builds)
    assert [n for n, _ in got["gas_protection_zone_1"]] == [1, 2] and [n for n, _ in got["gas_protection_zone_2"]] == [1, 2]
    assert "gas_safety_zone_3" not in got


def test_merge_is_the_exact_union_in_one_new_file_with_the_first_attributes(builds):
    p1, p2 = [p for _n, p in core.list_zone_builds(builds)["gas_protection_zone_2"]]
    before = _sha(builds)
    res = core.merge_zone_builds([p1, p2], builds)
    assert os.path.basename(res.path) == "gas_protection_zone_2_merged_1.shp" and res.parts == 2
    merged = gpd.read_file(res.path)
    a, b = gpd.read_file(p1).geometry.iloc[0], gpd.read_file(p2).geometry.iloc[0]
    assert len(merged) == 1 and merged.crs.to_epsg() == 32638
    assert merged.geometry.iloc[0].equals(unary_union([a, b])) or merged.geometry.iloc[0].symmetric_difference(
        unary_union([a, b])).area < 1e-6
    assert merged.geometry.iloc[0].area == pytest.approx(PIPE.buffer(25).union(CROSS.buffer(25)).area, rel=1e-6)
    assert (merged["Zone"][0], int(merged["Dist_m"][0])) == ("gas_protection_zone_2", 25)
    assert res.area_sum > res.area_union > max(a.area, b.area)               # the overlap is counted once
    # the sources are untouched: only new files appeared
    after = set(os.listdir(builds))
    assert {f for f in after if f.startswith("gas_protection_zone_2_merged_1")} and _sha(builds) != before
    for p in (p1, p2):
        assert os.path.exists(p)


def test_merging_never_overwrites_and_numbers_the_results(builds):
    paths = [p for _n, p in core.list_zone_builds(builds)["gas_protection_zone_1"]]
    r1 = core.merge_zone_builds(paths, builds)
    first = open(r1.path, "rb").read()
    r2 = core.merge_zone_builds(paths, builds)
    assert os.path.basename(r1.path).endswith("_merged_1.shp") and os.path.basename(r2.path).endswith("_merged_2.shp")
    assert open(r1.path, "rb").read() == first
    assert [n for n, _ in core.list_zone_builds(builds)["gas_protection_zone_1"]] == [1, 2]   # merged files are not builds


def test_different_zones_dissolve_into_one_polygon_named_after_the_smallest_distance(builds):
    z = core.list_zone_builds(builds)
    z4, z25 = z["gas_protection_zone_1"][1][1], z["gas_protection_zone_2"][0][1]
    res = core.merge_zone_builds([z25, z4], builds)                  # the order does not matter
    g = gpd.read_file(res.path)
    assert os.path.basename(res.path) == "gas_protection_zone_1_merged_1.shp" and len(g) == 1
    assert (g["Zone"][0], int(g["Dist_m"][0])) == ("gas_protection_zone_1", 4)
    want = unary_union([gpd.read_file(z4).geometry[0], gpd.read_file(z25).geometry[0]])
    assert g.geometry[0].symmetric_difference(want).area < 1e-6


def test_25m_corridor_and_100m_circle_become_one_shape_without_inner_boundary(tmp_path):
    """The user's case: the 25 m zone of the pipeline and the 100 m zone of the crossing."""
    out = tmp_path / "o"
    out.mkdir()
    core.build_buffers(_line_shp(tmp_path / "p.shp", PIPE), str(out), [(25, "gas_protection_zone_2")], 32638)
    core.build_buffers(_line_shp(tmp_path / "c.shp", CROSS), str(out), [(100, "gas_safety_zone_3")], 32638)
    res = core.merge_zone_builds([str(out / "gas_protection_zone_2_1.shp"), str(out / "gas_safety_zone_3_1.shp")],
                                 str(out))
    g = gpd.read_file(res.path)
    assert os.path.basename(res.path) == "gas_protection_zone_2_merged_1.shp" and int(g["Dist_m"][0]) == 25
    assert g.geom_type[0] == "Polygon" and len(g.geometry[0].interiors) == 0
    assert g.geometry[0].area == pytest.approx(PIPE.buffer(25).union(CROSS.buffer(100)).area, rel=1e-6)


def test_merge_while_building_leaves_out_a_same_named_zone_of_another_distance(tmp_path):
    out = tmp_path / "o"
    out.mkdir()
    core.build_buffers(_line_shp(tmp_path / "p.shp", PIPE), str(out), [(10, "gas_protection_zone_2")], 32638)
    written = core.build_buffers(_line_shp(tmp_path / "c.shp", CROSS), str(out), [Z2], 32638)
    logs = []
    assert core.merge_with_previous(written, str(out), logs.append) == []
    assert any("different distance" in m for m in logs)


def test_different_crs_is_refused(builds, tmp_path):
    z = core.list_zone_builds(builds)["gas_protection_zone_1"]
    other = tmp_path / "other"
    other.mkdir()
    g = gpd.read_file(z[1][1]).to_crs(32637)
    g.to_file(str(other / "gas_protection_zone_1_9.shp"), driver="ESRI Shapefile")
    with pytest.raises(core.MergeError) as e:
        core.merge_zone_builds([z[0][1], str(other / "gas_protection_zone_1_9.shp")], builds)
    assert e.value.code == "crs" and "32637" in e.value.detail and "32638" in e.value.detail


def test_bad_inputs(builds, tmp_path):
    z = core.list_zone_builds(builds)["gas_protection_zone_1"]
    with pytest.raises(core.MergeError) as e:
        core.merge_zone_builds([z[0][1]], builds)
    assert e.value.code == "need_two"
    pts = tmp_path / "pts"
    pts.mkdir()
    gpd.GeoDataFrame({"Zone": ["gas_protection_zone_1"], "Dist_m": [4]}, geometry=[Point(500000, 4650000)],
                     crs=32638).to_file(str(pts / "gas_protection_zone_1_5.shp"))
    with pytest.raises(core.MergeError) as e:
        core.merge_zone_builds([z[0][1], str(pts / "gas_protection_zone_1_5.shp")], builds)
    assert e.value.code == "geometry" and "Point" in e.value.detail
    nocrs = tmp_path / "nocrs"
    nocrs.mkdir()
    gpd.GeoDataFrame({"Zone": ["gas_protection_zone_1"], "Dist_m": [4]}, geometry=[Point(0, 0).buffer(1)], crs=None).to_file(
        str(nocrs / "gas_protection_zone_1_6.shp"))
    with pytest.raises(core.MergeError) as e:
        core.merge_zone_builds([z[0][1], str(nocrs / "gas_protection_zone_1_6.shp")], builds)
    assert e.value.code == "crs" and "no CRS" in e.value.detail


def test_disjoint_builds_become_one_feature_with_a_multipolygon(tmp_path):
    out = tmp_path / "o"
    out.mkdir()
    far = LineString([(510000, 4660000), (510100, 4660000)])
    core.build_buffers(_line_shp(tmp_path / "a.shp", PIPE), str(out), [Z1], 32638)
    core.build_buffers(_line_shp(tmp_path / "b.shp", far), str(out), [Z1], 32638)
    res = core.merge_zone_builds([p for _n, p in core.list_zone_builds(str(out))["gas_protection_zone_1"]], str(out))
    g = gpd.read_file(res.path)
    assert len(g) == 1 and g.geom_type[0] == "MultiPolygon" and len(g.geometry[0].geoms) == 2


def test_merge_with_previous_merges_each_new_build_with_the_earlier_ones_of_its_zone(tmp_path):
    out, src = tmp_path / "o", tmp_path / "s"
    out.mkdir()
    src.mkdir()
    core.build_buffers(_line_shp(src / "pipe.shp", PIPE), str(out), [Z1, Z2], 32638)          # earlier: _1
    logs = []
    written = core.build_buffers(_line_shp(src / "cross.shp", CROSS), str(out), [Z1, Z2], 32638)   # new: _2
    res = core.merge_with_previous(written, str(out), logs.append)
    assert sorted(os.path.basename(r.path) for r in res) == ["gas_protection_zone_1_merged_1.shp",
                                                              "gas_protection_zone_2_merged_1.shp"]
    z2 = gpd.read_file(os.path.join(str(out), "gas_protection_zone_2_merged_1.shp"))
    assert z2.geometry[0].area == pytest.approx(PIPE.buffer(25).union(CROSS.buffer(25)).area, rel=1e-6)


def test_merge_with_previous_with_nothing_earlier_does_nothing_and_never_raises(tmp_path):
    out, src = tmp_path / "o", tmp_path / "s"
    out.mkdir()
    src.mkdir()
    logs = []
    written = core.build_buffers(_line_shp(src / "pipe.shp", PIPE), str(out), [Z1], 32638)
    assert core.merge_with_previous(written, str(out), logs.append) == []
    assert any("nothing to merge" in m for m in logs) and not any("merged" in f for f in os.listdir(str(out)))
    # an earlier build in another CRS is only a logged warning: nothing merged, nothing raised
    gpd.read_file(written[0][1]).to_crs(32637).to_file(str(out / "gas_protection_zone_1_0.shp"), driver="ESRI Shapefile")
    logs.clear()
    w2 = core.build_buffers(_line_shp(src / "c.shp", CROSS), str(out), [Z1], 32638)
    assert core.merge_with_previous(w2, str(out), logs.append) == []
    assert any("not merged" in m and "crs" in m for m in logs), logs
    assert not any(f.startswith("gas_protection_zone_1_merged") for f in os.listdir(str(out)))
