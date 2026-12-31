import io
import sys
import unittest
import zipfile
from pathlib import Path


KOK = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(KOK / "arka-uc"))

from uygulama.iade import okuma  # noqa: E402


class IadeXmlTestleri(unittest.TestCase):
    def test_utf16_bomlu_xml_taninir(self):
        xml = '<?xml version="1.0" encoding="UTF-16"?><Invoice/>'.encode("utf-16")
        self.assertTrue(okuma._xml_mi(xml))

    def test_utf32_bomlu_xml_taninir(self):
        xml = '<?xml version="1.0" encoding="UTF-32"?><Invoice/>'.encode("utf-32")
        self.assertTrue(okuma._xml_mi(xml))

    def test_zip_icinde_tek_xml_ayristirilir(self):
        xml = b"<?xml version=\"1.0\"?><Invoice/>"
        bellek = io.BytesIO()
        with zipfile.ZipFile(bellek, "w") as arsiv:
            arsiv.writestr("fatura.xml", xml)
        self.assertEqual(xml, okuma.icerigi_normalize(bellek.getvalue()))

    def test_zip_icinde_birden_cok_xml_degistirilmez(self):
        bellek = io.BytesIO()
        with zipfile.ZipFile(bellek, "w") as arsiv:
            arsiv.writestr("bir.xml", b"<Invoice/>")
            arsiv.writestr("iki.xml", b"<Invoice/>")
        veri = bellek.getvalue()
        self.assertEqual(veri, okuma.icerigi_normalize(veri))


if __name__ == "__main__":
    unittest.main()
