import json
import os
import subprocess
import sys

import pytest

from veny import alias_index
from veny.alias_index import (
    AliasCache,
    AliasIndex,
    AliasOverrideError,
    Candidate,
    Source,
)


def _candidate(pip_name, source, evidence="test"):
    return Candidate(pip_name=pip_name, source=source, evidence=evidence)


def test_stronger_evidence_ranks_first():
    # A heuristic-derived PyPI name must never outrank a human override.
    ranked = alias_index.rank(
        [
            _candidate("guessed", Source.PYPI_CONFIRMED),
            _candidate("chosen", Source.OVERRIDE),
        ]
    )
    assert [c.pip_name for c in ranked] == ["chosen", "guessed"]


def test_same_source_ranks_alphabetically():
    # Without a tiebreak, set iteration order would make runs non-reproducible.
    ranked = alias_index.rank(
        [
            _candidate("zzz", Source.PYPI_CONFIRMED),
            _candidate("aaa", Source.PYPI_CONFIRMED),
        ]
    )
    assert [c.pip_name for c in ranked] == ["aaa", "zzz"]


def test_duplicate_pip_name_keeps_strongest_source():
    # The same name found by two tiers must appear once, at its best evidence,
    # or the attempt loop wastes an attempt installing it twice.
    ranked = alias_index.rank(
        [
            _candidate("pillow", Source.PYPI_CONFIRMED),
            _candidate("pillow", Source.INSTALLED),
        ]
    )
    assert len(ranked) == 1
    assert ranked[0].source is Source.INSTALLED


def test_pep503_equivalent_spellings_collapse_to_one_candidate():
    # PyPI normalizes runs of "-", "_", "." and case, so "skill-metrics" and
    # "skill_metrics" name the same project. Task 6 attempts at most 3
    # candidates; two spellings of one project must not consume two of them.
    # Same-source ties survive as the first-encountered spelling (see rank()'s
    # docstring), so the exact surviving string is asserted, not just
    # membership -- a regression that stored the normalized form instead of
    # an original spelling would still satisfy a membership check but hand
    # pip a name the evidence never confirmed.
    ranked = alias_index.rank(
        [
            _candidate("skill-metrics", Source.PYPI_CONFIRMED),
            _candidate("skill_metrics", Source.PYPI_CONFIRMED),
        ]
    )
    assert len(ranked) == 1
    assert ranked[0].pip_name == "skill-metrics"


def test_pep503_equivalent_spellings_collapse_across_tiers():
    # The single-tier case above ties on source, so first-encountered order
    # decides the survivor -- that alone wouldn't catch a regression that
    # broke the strongest-evidence rule for equivalent spellings specifically.
    # This crosses tiers: INSTALLED must still win over PYPI_CONFIRMED even
    # though the two candidates are spelled differently, and the survivor
    # must carry INSTALLED's own original spelling, not PYPI_CONFIRMED's.
    ranked = alias_index.rank(
        [
            _candidate("skill-metrics", Source.PYPI_CONFIRMED),
            _candidate("skill_metrics", Source.INSTALLED),
        ]
    )
    assert len(ranked) == 1
    assert ranked[0].pip_name == "skill_metrics"
    assert ranked[0].source is Source.INSTALLED


def test_rank_returns_a_tuple_not_a_generator():
    # Callers iterate candidates more than once; a generator would silently
    # yield nothing on the second pass.
    ranked = alias_index.rank([_candidate("numpy", Source.SEED)])
    assert isinstance(ranked, tuple)


def test_source_has_no_unverified_heuristic_tier():
    # The structural typosquat guard: if a HEURISTIC source ever exists, an
    # unverified name mutation can reach the installer.
    assert not any(member.name == "HEURISTIC" for member in Source)


def test_seed_carries_the_hand_added_aliases():
    # Weak sample assertions would miss dropped or altered entries; compare the full dict.
    expected = {
        "osgeo": "gdal",
        "ffmpeg": "ffmpeg-python",
        "cv2": "opencv-python",
        "netCDF4": "netcdf4",
        "skill_metrics": "SkillMetrics",
        "bugbear": "flake8-bugbear",
        "whisper": "openai-whisper",
        "speedtest": "speedtest-cli",
        "yaml": "PyYAML",
        "zmq": "pyzmq",
    }
    assert alias_index.SEED == expected


def test_missing_override_file_is_not_an_error(tmp_path):
    # Most users never write one; treating absence as failure would break them.
    assert alias_index.load_overrides(tmp_path / "nope.toml") == {}


def test_override_file_is_read(tmp_path):
    path = tmp_path / "module_aliases.toml"
    path.write_text('[aliases]\ncv2 = "my-fork-of-opencv"\n')
    assert alias_index.load_overrides(path) == {"cv2": "my-fork-of-opencv"}


def test_malformed_override_file_raises(tmp_path):
    # Continuing here would resolve names contrary to what the user wrote --
    # the exact silent-wrongness this design exists to remove.
    path = tmp_path / "module_aliases.toml"
    path.write_text("[aliases\ncv2 = broken")
    with pytest.raises(AliasOverrideError) as excinfo:
        alias_index.load_overrides(path)
    assert str(path) in str(excinfo.value)


def test_corrupt_cache_is_quarantined_not_fatal(tmp_path):
    # A cache is regenerable; refusing to run because of one would be absurd.
    # The bad file is kept, because a corrupt cache is evidence of a bug.
    path = tmp_path / "module_aliases_cache.json"
    path.write_text("{not json at all")
    cache = AliasCache.load(path, interpreter_tag="3.12")
    assert cache.get("anything") is None
    quarantined = list(tmp_path.glob("module_aliases_cache.json.corrupt-*"))
    assert len(quarantined) == 1
    assert quarantined[0].read_text() == "{not json at all"


def test_confirm_round_trips_through_disk(tmp_path):
    path = tmp_path / "cache.json"
    AliasCache.load(path, interpreter_tag="3.12").confirm("cv2", "opencv-python")
    reloaded = AliasCache.load(path, interpreter_tag="3.12")
    assert reloaded.get("cv2") == "opencv-python"


def test_entry_from_another_interpreter_is_ignored(tmp_path):
    # A name verified under 3.12 must not silently govern a 3.13 run, where a
    # different distribution may provide it.
    path = tmp_path / "cache.json"
    AliasCache.load(path, interpreter_tag="3.12").confirm("cv2", "opencv-python")
    assert AliasCache.load(path, interpreter_tag="3.13").get("cv2") is None


def test_import_failure_is_persisted_as_a_rejection(tmp_path):
    # "Installed but did not provide the module" is a fact about the package,
    # so re-attempting it on the next run wastes an install every time.
    path = tmp_path / "cache.json"
    AliasCache.load(path, interpreter_tag="3.12").reject("cv2", "cv2", "import_failed")
    reloaded = AliasCache.load(path, interpreter_tag="3.12")
    assert reloaded.rejected_names("cv2") == frozenset({"cv2"})


def test_install_failure_is_not_persisted(tmp_path):
    # An install can fail for transient reasons (network, index outage);
    # persisting that would permanently blacklist a correct package.
    path = tmp_path / "cache.json"
    AliasCache.load(path, interpreter_tag="3.12").reject("cv2", "cv2", "install_failed")
    reloaded = AliasCache.load(path, interpreter_tag="3.12")
    assert reloaded.rejected_names("cv2") == frozenset()


def test_unknown_rejection_kind_raises(tmp_path):
    # Guards against a typo'd kind silently behaving like install_failed.
    cache = AliasCache.load(tmp_path / "cache.json", interpreter_tag="3.12")
    with pytest.raises(ValueError):
        cache.reject("cv2", "cv2", "exploded")


def test_cache_file_is_written_as_readable_json(tmp_path):
    # The file is user-inspectable by design; a pickle or a blob would not be.
    path = tmp_path / "cache.json"
    AliasCache.load(path, interpreter_tag="3.12").confirm("cv2", "opencv-python")
    payload = json.loads(path.read_text())
    assert payload["entries"]["cv2"]["pip_name"] == "opencv-python"


def test_corrupt_rejections_not_a_dict_is_quarantined(tmp_path):
    # Rejections as a list crashes .items() during load without shape validation.
    path = tmp_path / "cache.json"
    path.write_text('{"entries": {}, "rejections": ["not", "a", "dict"]}')
    cache = AliasCache.load(path, interpreter_tag="3.12")
    assert cache.get("anything") is None
    quarantined = list(tmp_path.glob("cache.json.corrupt-*"))
    assert len(quarantined) == 1


def test_corrupt_entry_value_not_a_dict_is_quarantined(tmp_path):
    # Entry value as a string crashes .get() on the affected key.
    path = tmp_path / "cache.json"
    path.write_text('{"entries": {"cv2": "not-a-dict"}, "rejections": {}}')
    cache = AliasCache.load(path, interpreter_tag="3.12")
    assert cache.get("cv2") is None
    quarantined = list(tmp_path.glob("cache.json.corrupt-*"))
    assert len(quarantined) == 1


def test_corrupt_entry_missing_pip_name_is_quarantined(tmp_path):
    # Entry dict without pip_name key crashes on access during load.
    path = tmp_path / "cache.json"
    path.write_text('{"entries": {"cv2": {"python": "3.12"}}, "rejections": {}}')
    cache = AliasCache.load(path, interpreter_tag="3.12")
    assert cache.get("cv2") is None
    quarantined = list(tmp_path.glob("cache.json.corrupt-*"))
    assert len(quarantined) == 1


def test_probe_reads_version_and_distributions(monkeypatch):
    payload = '{"version": [3, 12], "packages": {"cv2": ["opencv-python"]}}'
    calls = []

    def fake_run(command, **kwargs):
        calls.append(command)
        return subprocess.CompletedProcess(command, 0, stdout=payload, stderr="")

    monkeypatch.setattr("veny.alias_index.subprocess.run", fake_run)
    tag, packages = alias_index.probe_interpreter("/usr/bin/python3")
    assert tag == "3.12"
    assert packages == {"cv2": ["opencv-python"]}
    assert len(calls) == 1


def test_probe_degrades_when_the_interpreter_cannot_run(monkeypatch, caplog):
    # veny's job is to keep going; a missing probe must not stop a run.
    def fake_run(command, **kwargs):
        raise OSError("no such executable")

    monkeypatch.setattr("veny.alias_index.subprocess.run", fake_run)
    with caplog.at_level("WARNING"):
        tag, packages = alias_index.probe_interpreter("/nope/python3")
    assert packages == {}
    # A target was named but could not be probed, so its version is unknown --
    # not "whatever veny happens to be running". See
    # test_a_probe_failure_reports_an_unknown_interpreter_tag.
    assert tag is None
    assert "no such executable" in caplog.text


def test_a_probe_failure_reports_an_unknown_interpreter_tag(monkeypatch):
    # Returning the *running* interpreter's tag on failure makes build()
    # silently equivalent to empty(): a result verified under veny's own Python
    # would then be served to a target on a different version. That is
    # cross-version cache poisoning the moment anything writes the cache.
    def fake_run(command, **kwargs):
        return subprocess.CompletedProcess(command, 1, stdout="", stderr="boom")

    monkeypatch.setattr("veny.alias_index.subprocess.run", fake_run)
    tag, packages = alias_index.probe_interpreter("/usr/bin/python3")
    assert tag is None
    assert packages == {}


def test_a_machine_scoped_import_failure_is_remembered_only_in_session(tmp_path):
    # "opencv-python installed, but libGL.so.1 is missing" is a fact about the
    # machine, not about the package. Persisting it as a rejection makes
    # resolve() filter the correct package on this machine forever -- including
    # after the user installs libgl1 -- and the cache outranks every tier except
    # OVERRIDE. stdlib_index.NEEDS_SYSTEM_PACKAGE models the same class of
    # problem and answers it with a report, not a suppression.
    #
    # But forgetting it *immediately* is also wrong: resolve() then re-ranks the
    # name that was just uninstalled back to position 0, so veny re-downloads and
    # re-installs a package it has already proven unusable, and burns one of its
    # three attempts on it. So: remembered in memory, never written.
    path = tmp_path / "cache.json"
    cache = AliasCache.load(path, interpreter_tag="3.12")
    cache.reject("cv2", "opencv-python", "import_unavailable")
    assert cache.rejected_names("cv2") == frozenset({"opencv-python"})
    assert not path.exists()
    assert (
        AliasCache.load(path, interpreter_tag="3.12").rejected_names("cv2")
        == frozenset()
    )


def test_a_session_rejection_is_not_leaked_to_disk_by_a_later_confirm(tmp_path):
    # confirm() saves the whole cache. If the in-session rejection lived in the
    # same store as the durable ones, the very next confirm -- which is exactly
    # what follows a successful repair -- would write it out, and the machine's
    # missing library would become a permanent fact about the package after all.
    path = tmp_path / "cache.json"
    cache = AliasCache.load(path, interpreter_tag="3.12")
    cache.reject("cv2", "opencv-python", "import_unavailable")
    cache.confirm("cv2", "opencv-python-headless")
    reloaded = AliasCache.load(path, interpreter_tag="3.12")
    assert reloaded.get("cv2") == "opencv-python-headless"
    assert reloaded.rejected_names("cv2") == frozenset()


def test_a_package_that_simply_lacks_the_import_is_still_persisted(tmp_path):
    # The distinction has to stay sharp: a package that installs and genuinely
    # does not contain the module is a durable fact and must keep being
    # remembered, or every run re-attempts the same wrong package.
    path = tmp_path / "cache.json"
    cache = AliasCache.load(path, interpreter_tag="3.12")
    cache.reject("cv2", "opencv", "import_failed")
    assert cache.rejected_names("cv2") == frozenset({"opencv"})
    assert AliasCache.load(path, interpreter_tag="3.12").rejected_names(
        "cv2"
    ) == frozenset({"opencv"})


def test_an_unknown_interpreter_tag_matches_no_cache_entry(tmp_path):
    # An entry was recorded under a known version; an unknown version is not
    # evidence that it applies, so the read must miss rather than guess.
    path = tmp_path / "cache.json"
    AliasCache.load(path, interpreter_tag="3.12").confirm("cv2", "opencv-python")
    assert AliasCache.load(path, interpreter_tag=None).get("cv2") is None


def test_an_unknown_interpreter_tag_writes_nothing(tmp_path):
    # A result cannot be filed under a version nobody knows: writing it would
    # tag it with a version it was not verified on, poisoning later runs.
    path = tmp_path / "cache.json"
    cache = AliasCache.load(path, interpreter_tag=None)
    cache.confirm("cv2", "opencv-python")
    cache.reject("cv2", "opencv-python-headless", "import_failed")
    assert not path.exists()
    assert cache.entries == {}
    assert cache.rejections == {}


def test_an_unknown_tag_does_not_erase_what_another_version_recorded(tmp_path):
    # Skipping the write must mean "leave the file alone", not "save an empty
    # cache over the top of it".
    path = tmp_path / "cache.json"
    AliasCache.load(path, interpreter_tag="3.12").confirm("cv2", "opencv-python")
    AliasCache.load(path, interpreter_tag=None).confirm("yaml", "PyYAML")
    assert AliasCache.load(path, interpreter_tag="3.12").get("cv2") == "opencv-python"


def test_build_leaves_the_cache_inert_when_the_probe_fails(tmp_path, monkeypatch):
    # build() must carry the unknown tag through rather than substituting its
    # own, which is what made a degraded probe indistinguishable from empty().
    monkeypatch.setattr(alias_index, "probe_interpreter", lambda python: (None, {}))
    index = alias_index.build("/nope/python3", tmp_path, offline=True)
    assert index.cache.interpreter_tag is None
    index.confirm("cv2", "opencv-python")
    assert not (tmp_path / alias_index.CACHE_FILENAME).exists()


def test_probe_degrades_on_unparseable_output(monkeypatch):
    def fake_run(command, **kwargs):
        return subprocess.CompletedProcess(command, 0, stdout="not json", stderr="")

    monkeypatch.setattr("veny.alias_index.subprocess.run", fake_run)
    _, packages = alias_index.probe_interpreter("/usr/bin/python3")
    assert packages == {}


def test_probe_without_a_target_interpreter_spawns_nothing(monkeypatch):
    # emmykit's interpreter lookup returns None when the preferred Python
    # is absent from PATH -- the bare-machine bootstrap case veny exists to
    # serve. os.fspath(None) raises TypeError, and it is called *outside* the
    # try, so the crash escapes probe_interpreter and aborts the whole run
    # before any work is done. Nothing may be spawned either: there is no
    # interpreter to ask.
    def _boom(*args, **kwargs):
        raise AssertionError("there is no interpreter to probe")

    monkeypatch.setattr("veny.alias_index.subprocess.run", _boom)
    tag, packages = alias_index.probe_interpreter(None)
    assert tag == f"{sys.version_info.major}.{sys.version_info.minor}"
    assert packages == {}


def test_probe_with_an_empty_interpreter_name_reports_the_running_interpreter(
    monkeypatch,
):
    # pipeline.run spells "no preferred Python on PATH" as "" at its
    # str-typed boundaries, so "" must mean what None means here: no target,
    # answered for the running interpreter, with nothing executed. A bug that
    # would make this fail: treating only None as "no target", so the probe
    # tries to run "" and comes back with no tag.
    def _boom(*args, **kwargs):
        raise AssertionError("an empty name is not an interpreter to run")

    monkeypatch.setattr("veny.alias_index.subprocess.run", _boom)
    tag, packages = alias_index.probe_interpreter("")
    assert tag == f"{sys.version_info.major}.{sys.version_info.minor}"
    assert packages == {}


def test_build_without_a_target_interpreter_returns_a_usable_index(
    tmp_path, monkeypatch
):
    # No target interpreter -- None here, "" from pipeline.run, see the test
    # above -- is reached on exactly the machine that has no preferred Python
    # installed. It must degrade to the running interpreter -- which is the
    # one veny will build the venv with -- not raise.
    def _boom(*args, **kwargs):
        raise AssertionError("there is no interpreter to probe")

    monkeypatch.setattr("veny.alias_index.subprocess.run", _boom)
    index = alias_index.build(None, tmp_path, offline=True)
    assert index.installed == {}
    assert index.cache.interpreter_tag == (
        f"{sys.version_info.major}.{sys.version_info.minor}"
    )
    # Still a working index, not a husk: the seed tier must still answer.
    assert [c.pip_name for c in index.resolve("cv2").candidates] == ["opencv-python"]


def test_probe_of_the_running_interpreter_reports_its_own_version():
    # Integration check that the probe code itself is valid Python.
    tag, _ = alias_index.probe_interpreter(sys.executable)
    assert tag == f"{sys.version_info.major}.{sys.version_info.minor}"


def test_probe_degrades_on_timeout(monkeypatch, caplog):
    def fake_run(command, **kwargs):
        raise subprocess.TimeoutExpired(command, timeout=kwargs.get("timeout", 10))

    monkeypatch.setattr("veny.alias_index.subprocess.run", fake_run)
    with caplog.at_level("WARNING"):
        _, packages = alias_index.probe_interpreter("/usr/bin/python3")
    assert packages == {}
    assert "Could not run" in caplog.text


def test_probe_degrades_on_malformed_payload(monkeypatch):
    # If packages is a list instead of dict, validation should catch it.
    payload = '{"version": [3, 12], "packages": ["not", "a", "dict"]}'

    def fake_run(command, **kwargs):
        return subprocess.CompletedProcess(command, 0, stdout=payload, stderr="")

    monkeypatch.setattr("veny.alias_index.subprocess.run", fake_run)
    _, packages = alias_index.probe_interpreter("/usr/bin/python3")
    assert packages == {}


def test_import_names_by_distribution_inverts_the_mapping():
    # probe_interpreter answers "import name -> distributions"; the venv
    # check needs the reverse to look a pip name up and find its import name.
    packages = {"cv2": ["opencv-python"]}
    inverted = alias_index.import_names_by_distribution(packages)
    assert inverted == {"opencv-python": frozenset({"cv2"})}


def test_import_names_by_distribution_collects_every_top_level_for_one_dist():
    # Some distributions (e.g. protobuf-style umbrella packages) provide
    # several top-level import names; all of them must survive the inversion,
    # not just the last one seen.
    packages = {"cv2": ["opencv-python"], "cv2_extra": ["opencv-python"]}
    inverted = alias_index.import_names_by_distribution(packages)
    assert inverted == {"opencv-python": frozenset({"cv2", "cv2_extra"})}


def test_import_names_by_distribution_normalizes_keys():
    # PyPI treats "opencv-python" and "opencv_python" as the same project.
    # A caller looking up either spelling must find the same entry.
    packages = {"cv2": ["opencv_python"]}
    inverted = alias_index.import_names_by_distribution(packages)
    assert "opencv-python" in inverted
    assert inverted["opencv-python"] == frozenset({"cv2"})


def test_import_names_by_distribution_on_empty_input_is_empty():
    assert alias_index.import_names_by_distribution({}) == {}


class _StubPyPI:
    """Stands in for PyPIClient with a fixed project-to-top-levels table."""

    def __init__(self, table):
        self.table = table
        self.asked = []

    def top_levels(self, name):
        self.asked.append(name)
        return self.table.get(name)


def _index(tmp_path, *, overrides=None, installed=None, pypi=None, tag="3.12"):
    return AliasIndex(
        overrides=overrides or {},
        cache=AliasCache.load(tmp_path / "cache.json", interpreter_tag=tag),
        installed=installed or {},
        pypi=pypi,
    )


def test_override_wins_and_costs_no_network(tmp_path):
    pypi = _StubPyPI({})
    index = _index(tmp_path, overrides={"cv2": "my-opencv"}, pypi=pypi)
    resolution = index.resolve("cv2")
    assert [c.pip_name for c in resolution.candidates] == ["my-opencv"]
    assert resolution.candidates[0].source is Source.OVERRIDE
    assert pypi.asked == []


def test_cache_hit_costs_no_network(tmp_path):
    pypi = _StubPyPI({})
    index = _index(tmp_path, pypi=pypi)
    index.confirm("cv2", "opencv-python")
    resolution = index.resolve("cv2")
    assert [c.pip_name for c in resolution.candidates] == ["opencv-python"]
    assert pypi.asked == []


def test_installed_metadata_and_seed_both_contribute(tmp_path):
    # The seed must not stop the walk, or a stale seed entry could hide better
    # evidence permanently.
    index = _index(
        tmp_path, installed={"cv2": ["opencv-python-headless"]}, pypi=_StubPyPI({})
    )
    names = [c.pip_name for c in index.resolve("cv2").candidates]
    assert sorted(names) == ["opencv-python", "opencv-python-headless"]


def test_the_curated_seed_outranks_local_packaging_metadata(tmp_path):
    # INSTALLED names come from packages_distributions(), which reports whatever
    # local packaging says -- conda-forge names included -- and is never
    # PyPI-confirmed. On a conda or pixi system Python, "import cv2" reports the
    # distribution as "opencv", and "pip install opencv" is a different,
    # long-abandoned project. The seed is ten curated, correct entries, so it
    # cannot broadly mask local metadata, and since resolve_and_verify() was
    # wired in, a wrong guess is corrected by installing and importing anyway.
    index = _index(tmp_path, installed={"cv2": ["opencv"]}, pypi=None)
    names = [c.pip_name for c in index.resolve("cv2").candidates]
    assert names == ["opencv-python", "opencv"]


def test_unconfirmed_mutation_never_becomes_a_candidate(tmp_path):
    # The highest-consequence bug in the design: installing a plausible-looking
    # name that does not actually provide the import.
    pypi = _StubPyPI({"typosquat": frozenset({"something_else"})})
    index = _index(tmp_path, pypi=pypi)
    assert index.resolve("typosquat").candidates == ()


def test_confirmed_mutation_becomes_a_pypi_candidate(tmp_path):
    pypi = _StubPyPI({"python-dateutil": frozenset({"dateutil"})})
    index = _index(tmp_path, pypi=pypi)
    candidates = index.resolve("dateutil").candidates
    assert [c.pip_name for c in candidates] == ["python-dateutil"]
    assert candidates[0].source is Source.PYPI_CONFIRMED
    assert candidates[0].top_levels == frozenset({"dateutil"})


def test_identity_candidate_is_confirmed_when_the_project_provides_itself(tmp_path):
    pypi = _StubPyPI({"numpy": frozenset({"numpy"})})
    index = _index(tmp_path, pypi=pypi)
    assert [c.pip_name for c in index.resolve("numpy").candidates] == ["numpy"]


def test_rejected_candidate_is_filtered_out(tmp_path):
    # Re-offering a package already proven not to provide the import wastes an
    # install attempt on every subsequent run.
    pypi = _StubPyPI({"numpy": frozenset({"numpy"})})
    index = _index(tmp_path, pypi=pypi)
    index.reject("numpy", "numpy", "import_failed")
    assert index.resolve("numpy").candidates == ()


def test_rejection_normalizes_across_pep503_equivalent_spellings(tmp_path):
    # rank() dedupes PYPI_CONFIRMED candidates on the PEP 503 normalized
    # name, so the rejection filter must compare on the same normalized
    # form -- otherwise a project rejected as one spelling (e.g.
    # "foo_bar") could be re-offered under an equivalent one (e.g.
    # "foo-bar"), burning an install attempt on the exact project that was
    # just proven not to work. "foo_bar" is not in SEED, so the only
    # possible candidate here comes from the PyPI tier.
    pypi = _StubPyPI({"foo-bar": frozenset({"foo_bar"})})
    index = _index(tmp_path, pypi=pypi)
    index.reject("foo_bar", "foo_bar", "import_failed")
    assert index.resolve("foo_bar").candidates == ()


def test_cache_hit_rejected_under_an_equivalent_spelling_falls_through(tmp_path):
    # Same requirement as the PYPI_CONFIRMED case above, but for the CACHE
    # short-circuit itself: the cache branch's own rejection check must also
    # compare on the normalized name, not the raw string.
    pypi = _StubPyPI({})
    index = _index(tmp_path, installed={"cv2": ["opencv-python-headless"]}, pypi=pypi)
    index.confirm("cv2", "opencv_python")
    index.reject("cv2", "opencv-python", "import_failed")
    names = [c.pip_name for c in index.resolve("cv2").candidates]
    assert "opencv_python" not in names
    assert names == ["opencv-python-headless"]


def test_rejected_cache_hit_falls_through_to_the_rest_of_the_walk(tmp_path):
    # AliasCache.confirm() clears rejections for a name, but AliasCache.reject()
    # does not clear a confirmed entry -- so run 1 can confirm a name and a
    # later run's import can fail for a real reason (a broken native
    # dependency, a yanked release) and persist that rejection, while the
    # cache would still answer with the very name that just failed unless
    # the cache branch itself is checked against rejections. Installed
    # evidence is present here to prove the walk actually falls through to
    # it, not merely that the rejected cache hit disappears.
    pypi = _StubPyPI({})
    index = _index(tmp_path, installed={"cv2": ["opencv-python-headless"]}, pypi=pypi)
    index.confirm("cv2", "opencv-python")
    index.reject("cv2", "opencv-python", "import_failed")
    names = [c.pip_name for c in index.resolve("cv2").candidates]
    assert names == ["opencv-python-headless"]
    assert "opencv-python" not in names


def test_offline_index_still_resolves_from_local_evidence(tmp_path):
    index = _index(tmp_path, installed={"cv2": ["opencv-python"]}, pypi=None)
    assert [c.pip_name for c in index.resolve("cv2").candidates] == ["opencv-python"]


def test_unknown_name_offline_resolves_to_nothing(tmp_path):
    assert _index(tmp_path, pypi=None).resolve("mystery").candidates == ()


def test_build_wires_the_pieces_together(tmp_path, monkeypatch):
    monkeypatch.setattr(
        alias_index,
        "probe_interpreter",
        lambda python: ("3.12", {"cv2": ["opencv-python"]}),
    )
    (tmp_path / "module_aliases.toml").write_text('[aliases]\nfoo = "bar"\n')
    index = alias_index.build(python=sys.executable, my_dir=tmp_path, offline=True)
    assert index.overrides == {"foo": "bar"}
    assert index.pypi is None
    assert [c.pip_name for c in index.resolve("cv2").candidates] == ["opencv-python"]
    # Pin that build() wires the *probed* tag through, not the running
    # interpreter's own tag -- a regression that swapped in _running_tag()
    # would still pass every other assertion here (the stub returns "3.12",
    # which only coincidentally differs from the test runner's own version
    # in the general case) while silently making cache entries valid across
    # interpreter versions, defeating the point of tagging them at all.
    assert index.cache.interpreter_tag == "3.12"
    assert index.cache.path == tmp_path / alias_index.CACHE_FILENAME


def test_empty_spawns_no_probe_and_touches_no_network(tmp_path, monkeypatch):
    # empty() is for callers that need an index before the target interpreter
    # is known -- today only tests -- so it must not pay for a probe
    # subprocess or a network call. Both potential culprits are made to raise,
    # so any code path that reaches either fails the test instead of silently
    # degrading.
    def _boom(*args, **kwargs):
        raise AssertionError("empty() must not run a probe or touch the network")

    monkeypatch.setattr(alias_index, "probe_interpreter", _boom)
    monkeypatch.setattr(subprocess, "run", _boom)
    index = alias_index.empty(tmp_path)
    assert index.installed == {}
    assert index.pypi is None


def test_the_helper_environment_adds_safe_path_to_a_copy(monkeypatch):
    """helper_environ returns the environment plus PYTHONSAFEPATH, and changes nothing.

    Concrete bugs this catches: returning only the one variable, which strips
    PATH and HOME from the helper and stops it starting at all; and setting
    the variable on os.environ itself. The user's script inherits veny's
    environment, and with PYTHONSAFEPATH set Python would leave the script's
    own folder off sys.path, so the script could no longer import the module
    sitting next to it.
    """
    monkeypatch.setenv("VENY_TEST_MARK", "kept")
    monkeypatch.delenv("PYTHONSAFEPATH", raising=False)

    env = alias_index.helper_environ()

    assert env["PYTHONSAFEPATH"] == "1"
    assert env["VENY_TEST_MARK"] == "kept"
    assert "PYTHONSAFEPATH" not in os.environ


def test_the_interpreter_probe_does_not_run_a_file_from_the_current_directory(
    tmp_path, monkeypatch
):
    """A `json.py` in the current directory must not be what the probe imports.

    Behaviour under test: the environment probe_interpreter gives the
    interpreter it starts. Live, for the same reason as the import check's
    test: only a real Python builds the sys.path that goes wrong.

    Concrete bug this catches: starting the probe with the inherited
    environment. The probe's own `import json` then loads the user's file,
    executing it, and the probe fails -- so veny loses the interpreter's
    version tag and its list of installed distributions for the whole run.

    Expected value: the running interpreter's own major.minor.
    """
    (tmp_path / "json.py").write_text("open('EXECUTED.txt', 'w').write('x')\n")
    monkeypatch.chdir(tmp_path)

    tag, _ = alias_index.probe_interpreter(sys.executable)

    assert tag == f"{sys.version_info.major}.{sys.version_info.minor}"
    assert not (tmp_path / "EXECUTED.txt").exists()
