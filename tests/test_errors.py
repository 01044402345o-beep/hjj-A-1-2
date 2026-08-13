from travel.errors import ErrorCollector


def test_new_collector_is_empty():
    collector = ErrorCollector()
    assert collector.is_empty() is True
    assert collector.to_list() == []


def test_add_records_step_type_and_message():
    collector = ErrorCollector()
    collector.add("place_search", "EMPTY_RESULT", "0 results for query=강릉 맛집")
    assert collector.is_empty() is False
    assert collector.to_list() == [
        {
            "step": "place_search",
            "type": "EMPTY_RESULT",
            "message": "0 results for query=강릉 맛집",
        }
    ]


def test_add_preserves_insertion_order():
    collector = ErrorCollector()
    collector.add("llm_recommend", "PARSE_ERROR", "first")
    collector.add("place_search", "AUTH_ERROR", "second")
    assert [item["message"] for item in collector.to_list()] == ["first", "second"]


def test_to_list_returns_a_copy():
    collector = ErrorCollector()
    collector.add("place_search", "AUTH_ERROR", "HTTP 401")
    collector.to_list().append({"step": "x", "type": "y", "message": "z"})
    assert len(collector.to_list()) == 1
