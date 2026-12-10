from src.slug import slugify


def test_basic():
    assert slugify('Hello World') == 'hello-world'


def test_punctuation():
    assert slugify('Spark: Agent Workbench!') == 'spark-agent-workbench'
