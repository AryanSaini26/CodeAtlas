"""Run once in an already prepared interpreter. No network access, models or user data."""

import sys


def starlette():
    from starlette.applications import Starlette
    from starlette.testclient import TestClient

    with TestClient(Starlette()) as client:
        assert client.get("/nonexistent").status_code == 404


def flask():
    from flask import Flask

    assert Flask(__name__).test_client().get("/").status_code == 404


def typer():
    from typer import Typer
    from typer.testing import CliRunner

    app = Typer()

    @app.command()
    def greet(name: str) -> None:
        print(name)

    result = CliRunner().invoke(app, ["--help"])
    if result.exception:
        raise result.exception
    assert "Usage" in result.output


def toolbelt():
    from requests_toolbelt import MultipartEncoder

    data = MultipartEncoder(fields={"example": "hello"})
    assert b"hello" in data.to_string()


if __name__ == "__main__":
    {"typer": typer, "flask": flask, "toolbelt": toolbelt, "starlette": starlette}[sys.argv[1]]()
