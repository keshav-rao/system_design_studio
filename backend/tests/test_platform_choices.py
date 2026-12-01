"""Platform questions and their deterministic effect on generated designs."""

import itertools
import json
import re

import pytest

from app.data.catalog_seed import SEED_COMPONENTS
from app.schemas.planner import InterviewAnswer, InterviewRequest
from app.services.planner import platform_service as ps
from app.services.planner.graph import ArchitecturePlannerGraph
from app.services.planner.interview_service import InterviewService
from app.services.planner.providers.mock_adapter import MockLLMAdapter

CATALOG = [
    {
        k: c[k]
        for k in ("slug", "name", "category", "layer", "protocols", "limits")
    }
    for c in SEED_COMPONENTS
]


def _walk(brief: str, picks: dict[str, str]) -> list:
    """Answer every question one at a time, as the UI does."""
    service, answers, seen = InterviewService(), [], []
    for _ in range(40):
        res = service.process_discovery(
            InterviewRequest(app_description=brief, answers=answers)
        )
        if res.completed:
            return seen
        q = res.questions[0]
        seen.append(q)
        answers.append(
            InterviewAnswer(question_id=q.id, answer=picks.get(q.id, q.options[0]))
        )
    raise AssertionError("discovery never finished")


async def _plan(choices: dict[str, str], brief: str = "A video platform like YouTube"):
    graph = ArchitecturePlannerGraph(llm_adapter=MockLLMAdapter())
    return await graph.plan(
        app_description=brief, catalog_context=CATALOG, platform_choices=choices
    )


@pytest.mark.parametrize("brief", ["YouTube video platform", "A todo list app"])
@pytest.mark.parametrize("cloud", [ps.AWS, ps.AZURE, ps.GCP, ps.NO_CLOUD])
def test_every_platform_question_is_asked_once(brief: str, cloud: str) -> None:
    seen = [q.id for q in _walk(brief, {"cloud_provider": cloud})]
    assert [i for i in seen if i in ps.QUESTION_IDS] == list(ps.QUESTION_IDS)
    assert len(seen) == len(set(seen))


def test_options_follow_the_chosen_cloud() -> None:
    def options(cloud: str, qid: str) -> str:
        q = next(
            q for q in ps.questions({"cloud_provider": cloud}) if q.id == qid
        )
        return " ".join(q.options)

    assert "AWS ECS" in options(ps.AWS, "backend_hosting")
    assert "AWS" not in options(ps.AZURE, "backend_hosting")
    assert "Azure Service Bus" in options(ps.AZURE, "message_broker")
    assert "SQS" not in options(ps.GCP, "message_broker")
    assert "DynamoDB" not in options(ps.AZURE, "primary_database")


def test_platform_answers_do_not_trigger_product_questions() -> None:
    plain = {q.id for q in _walk("A todo list app for a team", {})}
    for picks in itertools.product(ps._DATABASES, ps._BROKERS, ps._FRONTENDS):
        keys = ("primary_database", "message_broker", "frontend_hosting")
        assert {
            q.id
            for q in _walk("A todo list app for a team", dict(zip(keys, picks)))
        } == plain


@pytest.mark.asyncio
async def test_choices_replace_components_and_wording() -> None:
    state = await _plan(
        {
            "cloud_provider": ps.AZURE,
            "backend_hosting": "Azure AKS (Kubernetes)",
            "frontend_hosting": "Vercel",
            "backend_framework": "Node.js (Express)",
            "primary_database": "MySQL",
            "message_broker": "RabbitMQ",
        }
    )
    proposal = state["proposal"]
    slugs = {n["slug"] for n in proposal["nodes"]}
    assert {
        "mysql", "rabbitmq", "azure-blob-storage", "azure-front-door",
        "node-express-server", "vercel",
    } <= slugs
    assert not slugs & {
        "postgresql", "apache-kafka", "aws-s3", "cloudflare-cdn", "go-microservice"
    }
    nodes = {n["id"]: n for n in proposal["nodes"]}
    assert nodes["main_db"]["label"] == "MySQL · Authoritative Catalog"
    assert nodes["upload"]["config"]["hosting"] == "Azure AKS (Kubernetes)"
    assert nodes["auth"]["config"]["hosting"] == "Azure AKS (Kubernetes)"
    # Catalog facts must belong to the new component, not the replaced one.
    assert nodes["main_db"]["limits"] == next(
        c["limits"] for c in SEED_COMPONENTS if c["slug"] == "mysql"
    )
    text = json.dumps(
        [proposal["nodes"], proposal["assumptions"], proposal["summary"],
         proposal["edges"], proposal["alternatives_considered"]]
    )
    assert not re.search(r"PostgreSQL|Kafka", text.replace("replayable", ""))
    component = next(
        c for c in state["architecture_ir"]["components"] if c["id"] == "upload"
    )
    assert component["configuration"]["hosting"] == "Azure AKS (Kubernetes)"


@pytest.mark.asyncio
async def test_recommend_leaves_the_design_unchanged() -> None:
    answers = {q: "Recommend the right starting point" for q in ps.QUESTION_IDS}
    assert ps.extract_choices(answers) == {}
    base = (await _plan({}))["proposal"]
    assert {"postgresql", "apache-kafka", "aws-s3"} <= {
        n["slug"] for n in base["nodes"]
    }


@pytest.mark.asyncio
@pytest.mark.parametrize("brief", ["A video platform", "A dating app", "A todo app"])
async def test_every_choice_yields_a_catalog_valid_design(brief: str) -> None:
    baseline = {
        (i["rule_id"], i["severity"])
        for i in (await _plan({}, brief))["validation_issues"]
    }
    for cloud in (ps.AWS, ps.AZURE, ps.GCP, ps.NO_CLOUD):
        for question in ps.questions({"cloud_provider": cloud}):
            for option in question.options[:-1]:
                choices = {"cloud_provider": cloud, question.id: option}
                state = await _plan(choices, brief)
                assert state["proposal"], (choices, state["error_message"])
                issues = {
                    (i["rule_id"], i["severity"]) for i in state["validation_issues"]
                }
                new = issues - baseline
                assert not {i for i in new if i[0] == "video-streaming-flow"}, choices
                assert not {i for i in new if str(i[1]) == "error"}, (choices, new)


@pytest.mark.asyncio
async def test_frontend_host_is_connected() -> None:
    proposal = (await _plan({"frontend_hosting": "Netlify"}))["proposal"]
    pairs = {(e["source_id"], e["target_id"]) for e in proposal["edges"]}
    assert {("client", "web_frontend"), ("web_frontend", "gateway")} <= pairs
