class _connected:
    def panic_with(message: str, /) -> None:
        """A Temper panic, saying why."""
        from temper_core import panic

        panic(message)

    def json_value_of(text: str, /) -> object:
        """JSON text as Python's own values, for tests."""
        import json

        return json.loads(text)

    class JsonValueNavigator:
        """Rootling's JsonValueNavigator for Python: walks values as
        `json.loads` gives them (dict, list, str, int, float, bool, None)."""

        def kind(self, node: object, /) -> int:
            # bool before int: bool is a subclass of int.
            t = type(node)
            if t is dict:
                return 0
            if t is list:
                return 1
            if t is str:
                return 2
            if t is bool:
                return 6 if node else 7
            if t is int:
                return 3 if -0x8000000000000000 <= node <= 0x7FFFFFFFFFFFFFFF else 5  # type: ignore[operator]
            if t is float:
                return 4
            if node is None:
                return 8
            # Subclasses, as of dict or str, and tuples as arrays.
            if isinstance(node, dict):
                return 0
            if isinstance(node, (list, tuple)):
                return 1
            if isinstance(node, str):
                return 2
            if isinstance(node, bool):
                return 6 if node else 7
            if isinstance(node, int):
                return 3 if -0x8000000000000000 <= node <= 0x7FFFFFFFFFFFFFFF else 5
            if isinstance(node, float):
                return 4
            from temper_core import panic

            what = "a std/json tree? use JsonTreeNavigator" if isinstance(node, _JsonSyntaxTree) else type(node).__name__
            panic(f"JsonValueNavigator: not a JSON value as json.loads gives ({what})")

        def member_or(self, node: object, name: str, missing: object, /) -> object:
            return node.get(name, missing) if isinstance(node, dict) else missing

        def for_member(self, node: object, name: str, visit: _Callable[[str | None, int, object], None], /) -> None:
            if isinstance(node, dict):
                members: dict[str, object] = node
                if name in members:
                    visit(name, 0, members[name])

        def for_each_child(self, node: object, visit: _Callable[[str | None, int, object], None], /) -> None:
            if isinstance(node, dict):
                for name, value in node.items():
                    visit(name, 0, value)
            elif isinstance(node, (list, tuple)):
                for i, element in enumerate(node):
                    visit(None, i, element)

        def array_length(self, node: object, /) -> int:
            return len(node) if isinstance(node, (list, tuple)) else -1

        def member_count(self, node: object, /) -> int:
            return len(node)  # type: ignore[arg-type]

        def element(self, node: object, index: int, /) -> object:
            return node[index]  # type: ignore[index]

        def string_of(self, node: object, /) -> str:
            return node  # type: ignore[return-value]

        def integer_of(self, node: object, /) -> int:
            return node  # type: ignore[return-value]

        def float_of(self, node: object, /) -> float:
            return node  # type: ignore[return-value]

        def number_text_of(self, node: object, /) -> str:
            return str(node)

        def to_tree(self, node: object, /) -> _JsonSyntaxTree:
            # Not a JsonNavigator subclass: connected code comes before it.
            return _tree_of(self, node)  # type: ignore[arg-type]
