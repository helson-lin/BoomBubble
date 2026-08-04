from boombuble.orchestrator.dag import (
    DAG_STEPS,
    all_task_names,
    first_tasks,
    next_tasks_after,
    parallel_siblings,
)
from boombuble.schemas.enums import TaskName


def test_first_tasks():
    assert first_tasks() == [TaskName.VALIDATE_PRODUCT]


def test_parallel_group():
    sibs = parallel_siblings(TaskName.PROCESS_ASSETS)
    assert TaskName.PROCESS_ASSETS in sibs
    assert TaskName.SYNTHESIZE_VOICE in sibs
    assert len(sibs) == 2


def test_next_after_storyboard():
    nxt = next_tasks_after(TaskName.GENERATE_STORYBOARD)
    assert set(nxt) == {TaskName.PROCESS_ASSETS, TaskName.SYNTHESIZE_VOICE}


def test_all_task_names_unique():
    names = all_task_names()
    assert len(names) == len(set(names))
    assert len(names) == 9
    assert DAG_STEPS[-1] == TaskName.GENERATE_VARIANTS
