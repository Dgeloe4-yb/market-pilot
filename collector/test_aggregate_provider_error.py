import unittest
from unittest.mock import patch
from urllib.error import HTTPError

import aggregate


class ReportProviderErrorTests(unittest.TestCase):
    def test_http_402_is_surfaced_instead_of_returning_empty_content(self):
        response = HTTPError(
            aggregate.DS_URL, 402, "Payment Required", {}, None
        )
        with patch.object(aggregate, "_key", return_value="test-key"), patch.object(
            aggregate.urllib.request, "urlopen", side_effect=response
        ):
            with self.assertRaises(aggregate.DeepSeekAPIError) as raised:
                aggregate._call_report([], aggregate.REPORT_MODEL, False)

        self.assertEqual(raised.exception.status_code, 402)
        self.assertEqual(
            str(raised.exception),
            "DeepSeek API request failed (HTTP 402). Check API balance or billing.",
        )


if __name__ == "__main__":
    unittest.main()
