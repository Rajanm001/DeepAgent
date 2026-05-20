import pytest

from tools.browser import BrowserTool, UnsafeURLError, _validate_url


@pytest.mark.parametrize(
    "url",
    [
        "file:///etc/passwd",
        "ftp://example.com/data",
        "http://127.0.0.1/admin",
        "http://localhost/admin",
        "http://169.254.169.254/latest/meta-data/",
        "http://10.0.0.1/internal",
        "http://192.168.1.1/router",
    ],
)
def test_validate_url_rejects_unsafe(url):
    with pytest.raises(UnsafeURLError):
        _validate_url(url)


@pytest.mark.asyncio
async def test_browser_run_returns_failed_result_for_unsafe_url():
    tool = BrowserTool()
    result = await tool.run({"url": "http://127.0.0.1"})
    assert result.success is False
    assert result.output
