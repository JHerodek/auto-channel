import autochannel.pipeline.guardrails
import autochannel.pipeline.ideation
import autochannel.pipeline.script
import autochannel.pipeline.seo  # noqa: F401
from autochannel.jobs.registry import HANDLERS

PIPELINE_JOBS = {"ideation.generate", "script.generate", "script.guardrails", "seo.generate"}


def test_pipeline_job_types_have_handlers() -> None:
    assert set(HANDLERS) >= PIPELINE_JOBS
