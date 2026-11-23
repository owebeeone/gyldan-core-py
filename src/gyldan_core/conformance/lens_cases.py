"""Lens conformance cases. Supply the single storage_factory fixture.

A provider whose fixture build is slow may instead override `lens` to return
a root handle and the `LensFixture` already built in it, provided each case
gets its own storage.

Shape cases check that the lens fixture builds and reads back through today's
provider API. Scenario cases run graph selections (`gyldan_core.graph`) against
the provider and compare their results and deltas with `LensGraph`, an oracle
over the fixture data that never calls a provider or the evaluator. Each
oracle is also checked against the outcome the plan states, so a fixture edit
that changes a scenario's meaning fails loudly.
See dev-docs/LENS_CONFORMANCE_PLAN.md in the workspace root.
"""

import pytest

from gyldan_core import Condition, LayerChange, Look, NotThere, Version
from gyldan_core import HandleEnum as Mode
from gyldan_core import PropertyType as T
from gyldan_core import PropertyValue as V
from gyldan_core import Test as Predicate
from gyldan_core.graph import (
    Compare,
    Detail,
    Direction,
    Except,
    Exists,
    Follow,
    Ids,
    Intersect,
    Param,
    Rule,
    Scan,
    Selection,
    Step,
    Union,
    Where,
    advance,
    delta,
    evaluate,
    evaluate_set,
    evaluate_tracked,
)

from .lens_fixture import LensGraph, build_lens_fixture, property_value


def _ids(cursor):
    return {instance.get_instance_id() for instance in cursor}


def _ref(name):
    return {"ref": name}


# Oracle building blocks. Each takes fixture names and returns fixture names.


def changed_components(graph, tasks):
    links = graph.where(graph.into(tasks, "TaskComponent", "task"), "effect", "changes")
    return graph.out(links, "component")


def dependents(graph, components):
    """Components that depend directly on any of `components`."""
    links = graph.into(components, "ComponentDependency", "depends_on")
    return graph.out(links, "component")


def issues_on(graph, components):
    return graph.out(graph.into(components, "IssueComponent", "component"), "issue")


def requirements_direct(graph, components):
    return graph.into(components, "Requirement", "component")


def requirements_allocated(graph, components):
    allocations = graph.into(components, "Allocation", "component")
    responsibilities = graph.out(allocations, "responsibility")
    return graph.out(graph.into(responsibilities, "MustMeet", "responsibility"), "requirement")


def requirements_of(graph, components):
    return requirements_direct(graph, components) | requirements_allocated(graph, components)


def descendants(graph, tasks):
    found = set(tasks)
    frontier = set(tasks)
    while frontier:
        frontier = graph.into(frontier, "Task", "parent") - found
        found |= frontier
    return found


def prerequisites(graph, tasks):
    return graph.out(graph.into(tasks, "TaskDependency", "task"), "depends_on")


def completed_requests(graph, candidates):
    requests = graph.into(candidates, "ReviewRequest", "candidate")
    return {
        request for request in requests
        if graph.into({request}, "ReviewReport", "request")
    }


def current_decisions(graph, projects):
    decisions = graph.into(projects, "Decision", "project")
    return decisions - graph.out(graph.names("Decision"), "supersedes")


def blocking_issues(graph):
    return graph.out(graph.where(graph.names("IssueTask"), "relationship", "blocks"), "issue")


def cross_project_dependencies(graph):
    return {
        link for link in graph.names("TaskDependency")
        if graph.value(graph.value(link, "task"), "project")
        != graph.value(graph.value(link, "depends_on"), "project")
    }


def merge_detail(*levels):
    """Merge {name: detail} maps; a record reached twice keeps its highest detail."""
    rank = {"ref": 0, "summary": 1, "full": 2}
    merged = {}
    for level in levels:
        for name, detail in level.items():
            if name not in merged or rank[detail] > rank[merged[name]]:
                merged[name] = detail
    return merged


def at(detail, names):
    return {name: detail for name in names}


# Selections. The same scenarios written as graph queries for the provider.


def eq(prop, value, kind=T.STRING):
    return Condition.leaf(prop, Predicate.equals(V(value, kind)))


def out(prop):
    return Step(prop)


def into(concept, prop, where=None):
    return Step(prop, Direction.IN, concept, where)


def param(name):
    return Ids((Param(name),))


def changed_components_q(tasks):
    return Follow(tasks, (into("TaskComponent", "task", eq("effect", "changes")), out("component")))


def dependents_q(components):
    return Follow(components, (into("ComponentDependency", "depends_on"), out("component")))


def issues_on_q(components):
    return Follow(components, (into("IssueComponent", "component"), out("issue")))


def requirements_direct_q(components):
    return Follow(components, (into("Requirement", "component"),))


def requirements_allocated_q(components):
    return Follow(
        components,
        (
            into("Allocation", "component"),
            out("responsibility"),
            into("MustMeet", "responsibility"),
            out("requirement"),
        ),
    )


def requirements_q(components):
    return Union((requirements_direct_q(components), requirements_allocated_q(components)))


def descendants_q(tasks):
    return Follow(tasks, (into("Task", "parent"),), max_repeat=None, include_source=True)


def prerequisites_q(tasks):
    return Follow(tasks, (into("TaskDependency", "task"), out("depends_on")))


def completed_requests_q(candidates):
    return Where(
        Follow(candidates, (into("ReviewRequest", "candidate"),)),
        Exists((into("ReviewReport", "request"),)),
    )


def current_decisions_q(projects):
    return Where(
        Follow(projects, (into("Decision", "project"),)),
        Exists((into("Decision", "supersedes"),), negate=True),
    )


def blocking_issues_q():
    return Follow(Scan("IssueTask", eq("relationship", "blocks")), (out("issue"),))


def cross_project_q(equal=False):
    return Where(
        Scan("TaskDependency"),
        Compare((out("task"), out("project")), (out("depends_on"), out("project")), equal),
    )


SUMMARIES = {
    "Project": ("title",),
    "Task": ("title", "status"),
    "Issue": ("title", "severity", "status"),
    "Requirement": ("statement", "status"),
    "Document": ("title",),
    "Assignment": ("role",),
    "ReviewRequest": ("reviewer",),
    "TaskDependency": ("task", "depends_on"),
    "Decision": ("title",),
}


def lens_rules(*parts):
    """Build a Selection from (detail, set) pairs, naming rules by position."""
    rules = tuple(Rule(f"r{index}", node, level) for index, (level, node) in enumerate(parts))
    return Selection(rules, SUMMARIES)


FULL, SUMMARY, REF = Detail.FULL, Detail.SUMMARY, Detail.REF


# Role lenses. Each returns the oracle's {name: detail}, the selection, and
# its parameters by fixture name; fixture_params turns those into identities.


def fixture_params(fixture, params):
    return {key: fixture.id(name) for key, name in params.items()}


def director_lens(graph):
    projects = graph.names("Project")
    links = graph.into(projects, "ProjectDocument", "project")
    top_tasks = {
        task for task in graph.into(projects, "Task", "project")
        if graph.value(task, "parent") is None
    }
    expected = merge_detail(
        at("summary", projects),
        at("full", graph.out(graph.where(links, "role", "brief"), "document")),
        at("summary", graph.out(graph.where(links, "role", "primary"), "document")),
        at("summary", top_tasks),
        at("summary", blocking_issues(graph)),
        at("summary", current_decisions(graph, projects)),
        at("summary", cross_project_dependencies(graph)),
    )
    projects_q = Scan("Project")
    links_q = Follow(projects_q, (into("ProjectDocument", "project"),))
    selection = lens_rules(
        (SUMMARY, projects_q),
        (FULL, Follow(Where(links_q, eq("role", "brief")), (out("document"),))),
        (SUMMARY, Follow(Where(links_q, eq("role", "primary")), (out("document"),))),
        (SUMMARY, Where(Follow(projects_q, (into("Task", "project"),)),
                        Exists((out("parent"),), negate=True))),
        (SUMMARY, blocking_issues_q()),
        (SUMMARY, current_decisions_q(projects_q)),
        (SUMMARY, cross_project_q()),
    )
    return expected, selection, {}


def manager_lens(graph, stream="release1"):
    tasks = descendants(graph, {stream})
    focus = changed_components(graph, tasks)
    impact = focus | dependents(graph, focus)
    expected = merge_detail(
        at("full", tasks),
        at("summary", prerequisites(graph, tasks) - tasks),
        at("summary", graph.into(tasks, "Assignment", "task")),
        at("summary", issues_on(graph, impact)),
        at("summary", requirements_of(graph, focus)),
        at("summary", graph.out({stream}, "project")),
    )
    stream_q = descendants_q(param("stream"))
    focus_q = changed_components_q(stream_q)
    selection = lens_rules(
        (FULL, stream_q),
        (SUMMARY, Except(prerequisites_q(stream_q), stream_q)),
        (SUMMARY, Follow(stream_q, (into("Assignment", "task"),))),
        (SUMMARY, issues_on_q(Union((focus_q, dependents_q(focus_q))))),
        (SUMMARY, requirements_q(focus_q)),
        (SUMMARY, Follow(param("stream"), (out("project"),))),
    )
    return expected, selection, {"stream": stream}


def reviewer_lens(graph, agent="agent_a"):
    own = graph.where(graph.names("ReviewRequest"), "reviewer", agent)
    task = graph.out(own, "task")
    candidate = graph.out(own, "candidate")
    done = completed_requests(graph, candidate)
    reports = graph.into(done, "ReviewReport", "request")
    expected = merge_detail(
        at("full", own | task | candidate | done | reports),
        at("full", graph.into(reports, "Finding", "report")),
        at("full", requirements_of(graph, changed_components(graph, task))),
        at("summary", prerequisites(graph, task)),
        at("ref", graph.out(task, "project")),
    )
    own_q = Follow(param("agent"), (into("ReviewRequest", "reviewer"),))
    task_q = Follow(own_q, (out("task"),))
    candidate_q = Follow(own_q, (out("candidate"),))
    done_q = completed_requests_q(candidate_q)
    reports_q = Follow(done_q, (into("ReviewReport", "request"),))
    selection = lens_rules(
        (FULL, Union((own_q, task_q, candidate_q, done_q, reports_q))),
        (FULL, Follow(reports_q, (into("Finding", "report"),))),
        (FULL, requirements_q(changed_components_q(task_q))),
        (SUMMARY, prerequisites_q(task_q)),
        (REF, Follow(task_q, (out("project"),))),
    )
    return expected, selection, {"agent": agent}


def _version_text(version):
    return ";".join(f"{layer.handle_uuid}:{layer.change_number}" for layer in version.layers)


def _version_of(text):
    layers = []
    for part in text.split(";"):
        handle_uuid, change = part.rsplit(":", 1)
        layers.append(LayerChange(handle_uuid, int(change)))
    return Version(tuple(layers))


class LensCases:
    @pytest.fixture
    def lens(self, storage_factory):
        handle = storage_factory().get_handle("root")
        return handle, build_lens_fixture(handle)

    @pytest.fixture
    def graph(self):
        return LensGraph()

    # Helpers that read provider results as fixture names.

    @staticmethod
    def names(fixture, identities):
        return {fixture.name_of(identity) for identity in identities}

    @staticmethod
    def details(fixture, result):
        return {
            fixture.name_of(identity): level.name.lower()
            for identity, level in result.details().items()
        }

    @staticmethod
    def create(handle, fixture, concept, **values):
        """Create one record in its own transaction; returns its identity."""
        handle.start_transaction()
        identity = handle.get_instance(fixture.concepts[concept]).create_instance()
        instance = handle.get_instance(identity)
        for name, value in values.items():
            instance.set_property(name, value)
        handle.commit()
        return identity

    @staticmethod
    def change(handle, identity, **values):
        """Set or (with None) remove properties in one transaction."""
        handle.start_transaction()
        instance = handle.get_instance(identity)
        for name, value in values.items():
            if value is None:
                instance.remove_property(name)
            else:
                instance.set_property(name, value)
        handle.commit()

    # Shape: the fixture builds and reads back through today's API.

    def test_every_record_has_its_concept(self, lens, graph):
        handle, fixture = lens
        for name, identity in fixture.records.items():
            concept = fixture.concepts[graph.concept_of(name)]
            assert handle.get_instance(identity).get_concept_id() == concept

    def test_every_value_reads_back(self, lens):
        handle, fixture = lens
        kinds = {
            (concept["name"], prop["name"]): prop["type"]
            for concept in fixture.data["concepts"]
            for prop in concept["properties"]
        }
        for record in fixture.data["records"]:
            instance = handle.get_instance(fixture.id(record["id"]))
            for name, value in record["values"].items():
                expected = property_value(kinds[(record["concept"], name)], value, fixture.records)
                assert instance.get_property(name) == expected, (record["id"], name)

    def test_integers_are_exact_bigints(self, lens):
        handle, fixture = lens
        estimate = handle.get_instance(fixture.id("index_store")).get_property("estimate")
        assert estimate == V(1208925819614629174706176, T.BIGINT)

    def test_reference_definitions_name_their_targets(self, lens):
        handle, fixture = lens
        for concept in fixture.data["concepts"]:
            owner = handle.get_instance(fixture.concepts[concept["name"]])
            for prop in concept["properties"]:
                if prop["type"] == "reference":
                    definition = owner.get_property_definition(prop["name"])
                    target = definition.get_property("target_concept")
                    assert target.value == fixture.concepts[prop["target"]]

    def test_instances_of_each_concept(self, lens, graph):
        handle, fixture = lens
        for concept, identity in fixture.concepts.items():
            expected = {fixture.id(name) for name in graph.names(concept)}
            assert _ids(handle.instances_of(identity)) == expected, concept

    def test_reference_condition_finds_link_records(self, lens, graph):
        handle, fixture = lens
        condition = Condition.leaf(
            "component",
            Look.single_value(),
            Predicate.equals(V(fixture.id("store"), T.CONCEPT_INSTANCE)),
        )
        found = _ids(handle.find(fixture.concepts["IssueComponent"], condition))
        expected = graph.into({"store"}, "IssueComponent", "component")
        assert found == {fixture.id(name) for name in expected}
        assert len(expected) == 5

    # Scenarios.

    def test_relevance_through_impact(self, lens, graph):
        handle, fixture = lens
        params = {"task": fixture.id("paginate")}
        focus = changed_components(graph, {"paginate"})
        assert focus == {"api"}
        expected_without = issues_on(graph, focus)
        expected_with = issues_on(graph, focus | dependents(graph, focus))
        assert expected_without == {"iss_api_timeout"}
        assert expected_with == {"iss_api_timeout", "iss_ui_flicker"}

        components = changed_components_q(param("task"))
        without = evaluate_set(handle, issues_on_q(components), params)
        with_impact = evaluate_set(
            handle, issues_on_q(Union((components, dependents_q(components)))), params
        )
        assert self.names(fixture, without) == expected_without
        assert self.names(fixture, with_impact) == expected_with

    def test_moving_focus_delivers_only_the_new_issue(self, lens, graph):
        handle, fixture = lens
        before = issues_on(graph, changed_components(graph, {"paginate"}))
        moved = graph.with_record(
            "tc_paginate_auth", "TaskComponent",
            task=_ref("paginate"), component=_ref("auth"), effect="changes",
        )
        after = issues_on(moved, changed_components(moved, {"paginate"}))
        assert after - before == {"iss_auth_expiry"}
        assert before - after == set()

        selection = lens_rules((SUMMARY, issues_on_q(changed_components_q(param("task")))))
        params = {"task": fixture.id("paginate")}
        start = handle.get_version()
        self.create(
            handle, fixture, "TaskComponent",
            task=V(fixture.id("paginate"), T.CONCEPT_INSTANCE),
            component=V(fixture.id("auth"), T.CONCEPT_INSTANCE),
            effect=V("changes", T.STRING),
        )
        found = delta(handle, selection, start, handle.get_version(), params)
        assert self.names(fixture, found.added) == after - before
        assert found.removed == frozenset()
        assert dict(found.updated) == {}

    def test_two_paths_keep_a_requirement_until_both_break(self, lens, graph):
        handle, fixture = lens
        assert requirements_direct(graph, {"api"}) == {"req_fast_pages"}
        assert requirements_allocated(graph, {"api"}) == {"req_fast_pages"}
        short_removed = graph.with_values("req_fast_pages", component=None)
        both_removed = short_removed.with_values("mm_fast_serve", requirement=None)
        expected = [
            requirements_of(graph, {"api"}),
            requirements_of(short_removed, {"api"}),
            requirements_of(both_removed, {"api"}),
        ]
        assert expected == [{"req_fast_pages"}, {"req_fast_pages"}, set()]

        query = requirements_q(Ids((fixture.id("api"),)))
        versions = [handle.get_version()]
        self.change(handle, fixture.id("req_fast_pages"), component=None)
        versions.append(handle.get_version())
        self.change(handle, fixture.id("mm_fast_serve"), requirement=None)
        versions.append(handle.get_version())
        found = [self.names(fixture, evaluate_set(handle.at(v), query)) for v in versions]
        assert found == expected

        selection = lens_rules((FULL, query))
        broken = delta(handle, selection, versions[1], versions[2])
        assert self.names(fixture, broken.removed) == {"req_fast_pages"}

    def test_fanout_limit_keeps_first_issues_by_identity(self, lens, graph):
        handle, fixture = lens
        candidates = issues_on(graph, {"store"})
        assert len(candidates) == 5
        expected = set(sorted((fixture.id(name) for name in candidates))[:3])

        query = Follow(
            Ids((fixture.id("store"),)),
            (into("IssueComponent", "component"), out("issue")),
            fanout=3,
        )
        assert evaluate_set(handle, query) == expected

        start = handle.get_version()
        issue = self.create(handle, fixture, "Issue", title=V("Store issue 6", T.STRING))
        self.create(
            handle, fixture, "IssueComponent",
            issue=V(issue, T.CONCEPT_INSTANCE),
            component=V(fixture.id("store"), T.CONCEPT_INSTANCE),
        )
        now = set(sorted({fixture.id(name) for name in candidates} | {issue})[:3])
        found = delta(handle, lens_rules((REF, query)), start, handle.get_version())
        assert set(found.added) == now - expected
        assert set(found.removed) == expected - now

    def test_distant_author_is_a_reference_only(self, lens, graph):
        handle, fixture = lens
        documents = graph.out(
            graph.where(graph.into({"atlas"}, "ProjectDocument", "project"), "role", "brief"),
            "document",
        )
        expected = merge_detail(at("full", documents), at("ref", graph.out(documents, "author")))
        assert expected == {"doc_brief": "full", "ada": "ref"}

        briefs = Follow(
            Where(Follow(Ids((fixture.id("atlas"),)), (into("ProjectDocument", "project"),)),
                  eq("role", "brief")),
            (out("document"),),
        )
        result = evaluate(handle, lens_rules((FULL, briefs), (REF, Follow(briefs, (out("author"),)))))
        assert self.details(fixture, result) == expected
        author = result.records[fixture.id("ada")]
        assert dict(author[2]) == {}
        assert result.records[fixture.id("doc_brief")][2]["body"] == V(
            "Ship paginated results in Release 1.", T.STRING
        )

    def test_reviewer_sees_completed_reviews_not_others_in_progress(self, lens, graph):
        handle, fixture = lens
        own = graph.where(graph.names("ReviewRequest"), "reviewer", "agent_a")
        candidate = graph.out(own, "candidate")
        done = completed_requests(graph, candidate)
        reports = graph.into(done, "ReviewReport", "request")
        findings = graph.into(reports, "Finding", "report")
        expected = own | candidate | done | reports | findings
        assert expected == {
            "rr_a", "doc_spec", "rr_prev", "rep_prev", "find_page_size", "find_wording",
        }

        own_q = Follow(param("agent"), (into("ReviewRequest", "reviewer"),))
        candidate_q = Follow(own_q, (out("candidate"),))
        done_q = completed_requests_q(candidate_q)
        reports_q = Follow(done_q, (into("ReviewReport", "request"),))
        query = Union((own_q, candidate_q, done_q, reports_q,
                       Follow(reports_q, (into("Finding", "report"),))))
        found = evaluate_set(handle, query, {"agent": fixture.id("agent_a")})
        assert self.names(fixture, found) == expected
        assert fixture.id("rr_b") not in found

    def test_only_unsuperseded_decisions(self, lens, graph):
        handle, fixture = lens
        expected = current_decisions(graph, {"atlas"})
        assert expected == {"dec_cursor"}
        found = evaluate_set(handle, current_decisions_q(Ids((fixture.id("atlas"),))))
        assert self.names(fixture, found) == expected

    def test_cross_project_dependency(self, lens, graph):
        handle, fixture = lens
        expected = cross_project_dependencies(graph)
        assert expected == {"tdep_paginate_bsync"}
        assert self.names(fixture, evaluate_set(handle, cross_project_q())) == expected
        same = self.names(fixture, evaluate_set(handle, cross_project_q(equal=True)))
        assert same == graph.names("TaskDependency") - expected == {"tdep_login_paginate"}

    def test_schema_change_is_ordinary_data(self, lens, graph):
        handle, fixture = lens
        assert "priority" not in {
            prop["name"]
            for concept in graph.data["concepts"] if concept["name"] == "Issue"
            for prop in concept["properties"]
        }
        selection = lens_rules((REF, Scan("property")))
        start = handle.get_version()
        handle.start_transaction()
        definition = handle.get_instance(fixture.concepts["Issue"]).define_property(
            "priority", T.BIGINT, False
        )
        handle.commit()
        found = delta(handle, selection, start, handle.get_version())
        assert set(found.added) == {definition}
        assert found.removed == frozenset()

    def test_review_candidate_read_at_recorded_version(self, lens, graph):
        handle, fixture = lens
        original = graph.value("doc_spec", "body")
        assert original == "Offset pagination with a page size of 50."
        self.change(
            handle, fixture.id("rr_a"),
            candidate_version=V(_version_text(handle.get_version()), T.STRING),
        )
        self.change(handle, fixture.id("doc_spec"), body=V("Cursor pagination.", T.STRING))

        pinned = handle.get_instance(fixture.id("rr_a")).get_property("candidate_version").value
        selection = lens_rules((FULL, Follow(Ids((fixture.id("rr_a"),)), (out("candidate"),))))
        then = evaluate(handle.at(_version_of(pinned)), selection).records
        now = evaluate(handle, selection).records
        assert then[fixture.id("doc_spec")][2]["body"] == V(original, T.STRING)
        assert now[fixture.id("doc_spec")][2]["body"] == V("Cursor pagination.", T.STRING)

    # Incremental advance: it must agree with a full delta, and skip work when
    # a commit touches nothing the selection read.

    def test_advance_matches_full_delta_and_skips_unrelated_commits(self, lens):
        handle, fixture = lens
        stream_q = descendants_q(param("stream"))
        focus_q = changed_components_q(stream_q)
        selection = lens_rules(
            (FULL, stream_q),
            (SUMMARY, issues_on_q(Union((focus_q, dependents_q(focus_q))))),
            (SUMMARY, requirements_q(focus_q)),
        )
        params = {"stream": fixture.id("release1")}
        tracked = evaluate_tracked(handle, selection, params)
        ref = lambda name: V(fixture.id(name), T.CONCEPT_INSTANCE)  # noqa: E731

        def step(expect_affected, change):
            nonlocal tracked
            start = tracked.result.version
            change()
            moved = advance(handle, tracked)
            full = delta(handle, selection, start, handle.get_version(), params)
            assert moved.affected is expect_affected
            assert dict(moved.delta.added) == dict(full.added)
            assert moved.delta.removed == full.removed
            assert dict(moved.delta.updated) == dict(full.updated)
            fresh = evaluate_tracked(handle, selection, params)
            assert dict(moved.tracked.result.records) == dict(fresh.result.records)
            assert moved.tracked.dependencies == fresh.dependencies
            tracked = moved.tracked
            work.append(moved.work)
            return moved.delta

        work = []

        unrelated = step(False, lambda: self.change(
            handle, fixture.id("iss_b_core"), title=V("Sync cursor leaks again", T.STRING)))
        assert not unrelated.added and not unrelated.removed and not unrelated.updated

        retitled = step(True, lambda: self.change(
            handle, fixture.id("iss_ui_flicker"), title=V("List flickers", T.STRING)))
        assert self.names(fixture, retitled.updated) == {"iss_ui_flicker"}
        if work[-1] is not None:
            # Native advance: a title is projected, not walked, so no operator
            # node runs again and only the retitled record is projected again.
            nodes_evaluated, nodes_reused, projected, kept = work[-1]
            assert (nodes_evaluated, projected) == (0, 1)
            assert nodes_reused > 0 and kept > 0

        moved_focus = step(True, lambda: self.create(
            handle, fixture, "TaskComponent",
            task=ref("index_store"), component=ref("auth"), effect=V("changes", T.STRING)))
        assert self.names(fixture, moved_focus.added) == {"iss_auth_expiry"}

        new_child = step(True, lambda: self.create(
            handle, fixture, "Task", title=V("Load test", T.STRING), parent=ref("paginate")))
        assert len(new_child.added) == 1

        dropped = step(True, lambda: self.change(
            handle, fixture.id("tc_login_ui"), effect=V("uses", T.STRING)))
        assert self.names(fixture, dropped.removed) == {"req_login"}

        quiet = step(False, lambda: self.change(
            handle, fixture.id("doc_arch"), body=V("Revised architecture.", T.STRING)))
        assert not quiet.added and not quiet.removed and not quiet.updated

    def test_advance_sees_a_new_property_in_a_full_projection(self, lens):
        handle, fixture = lens
        selection = lens_rules((FULL, Ids((fixture.id("iss_api_timeout"),))))
        tracked = evaluate_tracked(handle, selection)
        handle.start_transaction()
        handle.get_instance(fixture.concepts["Issue"]).define_property("priority", T.BIGINT, False)
        handle.get_instance(fixture.id("iss_api_timeout")).set_property("priority", V(1, T.BIGINT))
        handle.commit()
        moved = advance(handle, tracked)
        assert moved.affected
        entry = moved.delta.updated[fixture.id("iss_api_timeout")]
        assert entry[2]["priority"] == V(1, T.BIGINT)

    def test_advance_sees_a_new_record_with_no_values(self, lens):
        handle, fixture = lens
        selection = lens_rules((SUMMARY, Scan("Project")))
        tracked = evaluate_tracked(handle, selection)
        handle.start_transaction()
        bare = handle.get_instance(fixture.concepts["Project"]).create_instance()
        handle.commit()
        moved = advance(handle, tracked)
        assert moved.affected
        assert set(moved.delta.added) == {bare}
        assert moved.delta.added[bare][2] == {}

    # Delivery: each record carries its latest change per layer, an edit
    # precondition for the client, and the rules that reached it.

    @staticmethod
    def latest_changes(handle, identity):
        """The oracle: the last entry of the record's history in each layer."""
        found = []
        for layer in handle.get_version().layers:
            try:
                history = handle.history(identity, layer_uuid=layer.handle_uuid)
            except NotThere:
                continue
            if history:
                found.append(history[-1])
        return tuple(found)

    def test_each_record_carries_its_latest_changes_and_rules(self, lens, graph):
        handle, fixture = lens
        focus = changed_components(graph, {"paginate"})
        issues = issues_on(graph, focus)
        assert focus and issues
        self.change(handle, fixture.id(sorted(issues)[0]), title=V("Retitled", T.STRING))
        focus_q = changed_components_q(param("task"))
        selection = lens_rules(
            (FULL, focus_q), (SUMMARY, issues_on_q(focus_q)), (REF, Scan("Component")),
        )
        result = evaluate(handle, selection, {"task": fixture.id("paginate")})
        components = {
            fixture.name_of(identity) for identity in evaluate_set(handle, Scan("Component"))
        }
        expected_rules = {}
        for name in components:
            expected_rules[name] = (("r0",) if name in focus else ()) + ("r2",)
        for name in issues:
            expected_rules[name] = ("r1",)
        assert {
            fixture.name_of(identity): record.rules for identity, record in result.records.items()
        } == expected_rules
        for identity, record in result.records.items():
            if record.detail is REF:
                assert record.changes == ()
            else:
                assert record.changes == self.latest_changes(handle, identity)
                assert record.changes
        retitled = result.records[fixture.id(sorted(issues)[0])]
        assert retitled.changes == (handle.get_version().layers[0],)

    def test_a_write_outside_the_projection_moves_the_latest_change(self, lens):
        handle, fixture = lens
        summary, reference = fixture.id("iss_ui_flicker"), fixture.id("iss_api_timeout")
        selection = lens_rules((SUMMARY, Ids((summary,))), (REF, Ids((reference,))))
        tracked = evaluate_tracked(handle, selection)
        start = handle.get_version()
        # `project` is not among the Issue summary fields.
        self.change(handle, summary, project=None)
        self.change(handle, reference, title=V("Timeout, again", T.STRING))
        found = delta(handle, selection, start, handle.get_version())
        moved = advance(handle, tracked)
        for change in (found, moved.delta):
            assert set(change.updated) == {summary}
            assert not change.added and not change.removed
            record = change.updated[summary]
            assert record.values == tracked.result.records[summary].values
            assert record.changes == self.latest_changes(handle, summary)
            assert record.changes != tracked.result.records[summary].changes
        assert dict(moved.tracked.result.records) == dict(
            evaluate(handle, selection).records)

    def test_leaving_the_focus_rule_changes_the_rules(self, lens, graph):
        handle, fixture = lens
        assert "auth" not in changed_components(graph, {"paginate"})
        selection = lens_rules(
            (FULL, changed_components_q(param("task"))), (SUMMARY, Scan("Component")),
        )
        params = {"task": fixture.id("paginate")}
        auth = fixture.id("auth")
        tracked = evaluate_tracked(handle, selection, params)
        assert tracked.result.records[auth].rules == ("r1",)

        def step(change):
            nonlocal tracked
            start = tracked.result.version
            change()
            full = delta(handle, selection, start, handle.get_version(), params)
            moved = advance(handle, tracked)
            assert dict(moved.delta.updated) == dict(full.updated)
            assert dict(moved.delta.added) == dict(full.added)
            assert moved.delta.removed == full.removed
            assert dict(moved.tracked.result.records) == dict(
                evaluate(handle, selection, params).records)
            tracked = moved.tracked
            return full

        link = None

        def enter():
            nonlocal link
            link = self.create(
                handle, fixture, "TaskComponent",
                task=V(fixture.id("paginate"), T.CONCEPT_INSTANCE),
                component=V(auth, T.CONCEPT_INSTANCE), effect=V("changes", T.STRING),
            )

        entered = step(enter)
        assert set(entered.updated) == {auth}
        assert entered.updated[auth].rules == ("r0", "r1")
        assert entered.updated[auth].detail is FULL

        left = step(lambda: self.change(handle, link, effect=V("uses", T.STRING)))
        assert set(left.updated) == {auth}
        assert not left.removed
        assert left.updated[auth].rules == ("r1",)
        assert left.updated[auth].detail is SUMMARY

    def test_latest_changes_follow_the_view_layers(self, lens):
        handle, fixture = lens
        issue = fixture.id("iss_ui_flicker")
        root_change = handle.history(issue)[-1]
        child = handle.create_handle(Mode.OVERLAY)
        child.start_transaction()
        child.get_instance(issue).set_property("title", V("Flicker in the child", T.STRING))
        child_number = child.commit()
        child_layer = child.get_version().layers[0].handle_uuid
        selection = lens_rules((FULL, Ids((issue,))))
        expected = tuple(
            change for layer in child.get_version().layers
            for change in (LayerChange(child_layer, child_number), root_change)
            if change.handle_uuid == layer.handle_uuid
        )
        assert len(expected) == 2
        assert evaluate(child, selection).records[issue].changes == expected
        assert evaluate(handle, selection).records[issue].changes == (root_change,)

    # A provider may evaluate selections natively. Its results and read sets
    # must equal the reference evaluator's, for every operator.

    def test_native_and_reference_evaluators_agree(self, lens):
        handle, fixture = lens
        projects_q = Scan("Project")
        stream_q = descendants_q(param("stream"))
        focus_q = changed_components_q(stream_q)
        selections = [
            lens_rules(
                (SUMMARY, projects_q),
                (FULL, Follow(Where(Follow(projects_q, (into("ProjectDocument", "project"),)),
                                    eq("role", "brief")), (out("document"),))),
                (SUMMARY, Where(Follow(projects_q, (into("Task", "project"),)),
                                Exists((out("parent"),), negate=True))),
                (SUMMARY, blocking_issues_q()),
                (SUMMARY, current_decisions_q(projects_q)),
                (REF, cross_project_q()),
                (SUMMARY, cross_project_q(equal=True)),
            ),
            lens_rules(
                (FULL, stream_q),
                (SUMMARY, Except(prerequisites_q(stream_q), stream_q)),
                (SUMMARY, Intersect((Follow(stream_q, (into("Assignment", "task"),)),
                                     Scan("Assignment")))),
                (SUMMARY, Follow(Union((focus_q, dependents_q(focus_q))),
                                 (into("IssueComponent", "component"), out("issue")), fanout=2)),
                (REF, requirements_q(focus_q)),
                (SUMMARY, completed_requests_q(Scan("Document"))),
            ),
            lens_rules(
                (FULL, Scan("Issue")),
                (FULL, Scan("Task", eq("status", "open"))),
                (SUMMARY, Follow(param("stream"), (into("Task", "parent"),),
                                 min_repeat=2, max_repeat=None)),
                (REF, Ids((fixture.id("atlas"), Param("stream")))),
            ),
        ]
        params = {"stream": fixture.id("release1")}
        for selection in selections:
            native = evaluate_tracked(handle, selection, params)
            reference = evaluate_tracked(handle, selection, params, reference=True)
            assert native.result.version == reference.result.version
            assert dict(native.result.records) == dict(reference.result.records)
            for part in ("reads", "whole", "inward", "scans"):
                mine, theirs = getattr(native.dependencies, part), getattr(
                    reference.dependencies, part)
                if mine != theirs:
                    def describe(item):
                        identity = item[0] if isinstance(item, tuple) else item
                        instance = handle.get_instance(identity)
                        return (item, instance.get_concept_name(),
                                instance.get_property_or("name", None))
                    raise AssertionError((part, [describe(x) for x in sorted(mine - theirs)],
                                          [describe(x) for x in sorted(theirs - mine)]))
            pinned = handle.at(native.result.version)
            assert dict(evaluate(pinned, selection, params).records) == dict(
                evaluate(pinned, selection, params, reference=True).records)

    # Role lenses.

    def test_director_lens(self, lens, graph):
        handle, fixture = lens
        expected, selection, _ = director_lens(graph)
        assert expected == {
            "atlas": "summary", "borealis": "summary",
            "doc_brief": "full", "doc_arch": "summary",
            "release1": "summary", "b_sync": "summary",
            "iss_login_block": "summary", "dec_cursor": "summary",
            "tdep_paginate_bsync": "summary",
        }
        assert self.details(fixture, evaluate(handle, selection)) == expected

    def test_manager_lens(self, lens, graph):
        handle, fixture = lens
        assert descendants(graph, {"release1"}) == {
            "release1", "paginate", "login_form", "index_store"}
        expected, selection, params = manager_lens(graph)
        assert "iss_auth_expiry" not in expected
        assert len(expected) == 20
        result = evaluate(handle, selection, fixture_params(fixture, params))
        assert self.details(fixture, result) == expected

    def test_reviewer_lens(self, lens, graph):
        handle, fixture = lens
        expected, selection, params = reviewer_lens(graph)
        assert expected == {
            "rr_a": "full", "paginate": "full", "doc_spec": "full",
            "rr_prev": "full", "rep_prev": "full",
            "find_page_size": "full", "find_wording": "full",
            "req_fast_pages": "full", "b_sync": "summary", "atlas": "ref",
        }
        result = evaluate(handle, selection, fixture_params(fixture, params))
        assert self.details(fixture, result) == expected

    def test_adjudicator_lens(self, lens, graph):
        handle, fixture = lens
        requests = graph.into({"doc_spec"}, "ReviewRequest", "candidate")
        reports = graph.into(requests, "ReviewReport", "request")
        expected = merge_detail(
            at("full", {"doc_spec"} | reports | graph.into(reports, "Finding", "report")),
            at("summary", requests),
        )
        assert expected == {
            "doc_spec": "full", "rep_prev": "full",
            "find_page_size": "full", "find_wording": "full",
            "rr_prev": "summary", "rr_a": "summary", "rr_b": "summary",
        }

        requests_q = Follow(param("candidate"), (into("ReviewRequest", "candidate"),))
        reports_q = Follow(requests_q, (into("ReviewReport", "request"),))
        selection = lens_rules(
            (FULL, Union((param("candidate"), reports_q,
                          Follow(reports_q, (into("Finding", "report"),))))),
            (SUMMARY, requests_q),
        )
        result = evaluate(handle, selection, {"candidate": fixture.id("doc_spec")})
        assert self.details(fixture, result) == expected

    def test_executor_lens(self, lens, graph):
        handle, fixture = lens
        task = {"paginate"}
        mine = graph.where(graph.into(task, "Assignment", "task"), "agent", "agent_exec")
        expected = merge_detail(
            at("full", task | graph.into(task, "Task", "parent") | mine
               | prerequisites(graph, task)),
            at("summary", graph.out(task, "parent")),
            at("summary", requirements_of(graph, changed_components(graph, task))),
            at("summary", graph.out(task, "project")),
        )
        assert expected == {
            "paginate": "full", "index_store": "full", "asg_exec_paginate": "full",
            "b_sync": "full", "release1": "summary", "req_fast_pages": "summary",
            "atlas": "summary",
        }

        task_q = param("task")
        mine_q = Intersect((
            Follow(task_q, (into("Assignment", "task"),)),
            Follow(param("agent"), (into("Assignment", "agent"),)),
        ))
        selection = lens_rules(
            (FULL, Union((task_q, Follow(task_q, (into("Task", "parent"),)), mine_q,
                          prerequisites_q(task_q)))),
            (SUMMARY, Follow(task_q, (out("parent"),))),
            (SUMMARY, requirements_q(changed_components_q(task_q))),
            (SUMMARY, Follow(task_q, (out("project"),))),
        )
        params = {"task": fixture.id("paginate"), "agent": fixture.id("agent_exec")}
        assert self.details(fixture, evaluate(handle, selection, params)) == expected
