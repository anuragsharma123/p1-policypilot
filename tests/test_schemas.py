from policypilot.agent.schemas import Citation


def test_citation_load():
    #Citation()
    assert Citation.model_json_schema()["required"][0]=="doc_id" 
    