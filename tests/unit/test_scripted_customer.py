from support_agent.evaluation.scripted_customer import ScriptedCustomer


def test_lines_come_out_in_order_then_none() -> None:
    customer = ScriptedCustomer(["first", "second"])
    assert customer.next_message() == "first"
    assert customer.next_message("a reply") == "second"
    assert customer.next_message() is None
    assert customer.next_message() is None


def test_agent_replies_do_not_change_the_script() -> None:
    one = ScriptedCustomer(["a", "b"])
    two = ScriptedCustomer(["a", "b"])
    assert one.next_message("hello") == two.next_message("goodbye")
    assert one.next_message("x") == two.next_message("y")


def test_script_is_copied() -> None:
    lines = ["a", "b"]
    customer = ScriptedCustomer(lines)
    lines.clear()
    assert customer.next_message() == "a"
