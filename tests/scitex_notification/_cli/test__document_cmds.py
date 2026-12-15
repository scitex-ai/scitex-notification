"""`scitex-notification document ...` through Click's runner (dry runs only)."""

import json

import pytest
from click.testing import CliRunner

pytest.importorskip("PIL")

from scitex_notification._cli import main  # noqa: E402


@pytest.fixture
def run(tmp_path):
    env = {
        "SCITEX_NOTIFICATION_DOCUMENTS_DIR": str(tmp_path / "store"),
        "SCITEX_NOTIFICATION_RATE_LIMIT_DIR": str(tmp_path / "rate"),
        "SCITEX_NOTIFICATION_CONFIG": str(tmp_path / "none.yaml"),
        "SCITEX_DIR": str(tmp_path / "scitex"),
    }

    def invoke(*args):
        result = CliRunner().invoke(main, ["document", *args], env=env)
        return result.exit_code, json.loads(result.output)

    return invoke


def test_fax_dry_run_send(run):
    # Arrange
    args = [
        "send",
        "03-1234-5678",
        "--text",
        "hello",
        "--transport",
        "fax",
    ]
    # Act
    code, out = run(*args)
    # Assert
    assert (code, out["job"]["status"], out["job"]["to"]) == (
        0,
        "dry_run",
        "+81312345678",
    )


def test_bad_number_exits_2(run):
    # Arrange
    args = ["send", "12", "--text", "hello", "--transport", "fax"]
    # Act
    code, out = run(*args)
    # Assert
    assert (code, out["success"]) == (2, False)


def test_status_of_a_sent_job(run):
    # Arrange
    _, sent = run("send", "desk", "--text", "hello")
    # Act
    code, out = run("show-status", sent["job"]["job_id"])
    # Assert
    assert (code, out["job"]["transport"]) == (0, "pdf")


def test_list_jobs_shows_the_sent_job(run):
    # Arrange
    run("send", "desk", "--text", "hello")
    # Act
    code, out = run("list-jobs")
    # Assert
    assert (code, len(out["jobs"])) == (0, 1)


def test_receive_from_drop_folder(run, tmp_path):
    # Arrange
    (tmp_path / "drop").mkdir()
    (tmp_path / "drop" / "a.pdf").write_bytes(b"%PDF-1.4\n<< /Type /Page >>\n%%EOF\n")
    # Act
    code, out = run("receive", str(tmp_path / "drop"), "--transport", "fax")
    # Assert
    assert (code, [d["transport"] for d in out["documents"]]) == (0, ["fax"])


def test_check_number_gives_e164_and_national(run):
    # Arrange
    number = "06-6123-4567"
    # Act
    code, out = run("check-number", number)
    # Assert
    assert (code, out["e164"], out["national"]) == (0, "+81661234567", "0661234567")


def test_show_profile_for_fax_defaults_to_dry_run(run):
    # Arrange
    args = ["show-profile", "--transport", "fax"]
    # Act
    code, out = run(*args)
    # Assert
    assert (code, out["profile"]["backend"]) == (0, "dry-run")
