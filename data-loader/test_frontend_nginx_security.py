"""Static checks; do not replace a real nginx integration test."""
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]

class FrontendNginxSecurityTests(unittest.TestCase):
    def test_headers_cover_frontend_and_nginx_errors(self):
        config = (ROOT / 'frontend/nginx.conf').read_text()
        for header, value in [('X-Content-Type-Options', 'nosniff'),
                              ('X-Frame-Options', 'DENY'), ('Referrer-Policy', 'no-referrer')]:
            self.assertIn(f'add_header {header} "{value}" always;', config)
            self.assertIn(f'proxy_hide_header {header};', config)
        self.assertNotIn('proxy_hide_header Cache-Control', config)
        self.assertIn('proxy_pass http://backend:17700/api/;', config)
        self.assertLess(config.index('add_header X-Content-Type-Options'), config.index('location / {'))
        self.assertNotIn('add_header Strict-Transport-Security', config)

if __name__ == '__main__': unittest.main()
