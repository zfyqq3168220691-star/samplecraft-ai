"""Download the explicitly reviewed six Wikimedia photos, never an unbounded crawl.

No inference. Metadata and images stay in the ignored local directory.
"""
import hashlib
import html
import io
import json
import re
import sys
import urllib.parse
import urllib.request
from pathlib import Path
from PIL import Image

FILES = [
    ('kitchen', 'Kitchen utensils.jpg', 'CC0'),
    ('fruit', 'Bowl of Fruit.jpg', 'CC0'),
    ('chair', 'Chair.JPG', 'CC0'),
    ('bicycle', 'Parked bicycle.JPG', 'CC BY 3.0'),
    ('bicycles', 'Parked bicycles.jpg', 'CC BY-SA 4.0'),
    ('chairs', 'Pair of chairs - Golden Gate Park.jpg', 'CC0'),
]


def fetch(url, limit):
    request = urllib.request.Request(url, headers={'User-Agent': 'SampleCraftAI/0.1 (local annotation prototype)'})
    with urllib.request.urlopen(request, timeout=30) as response:
        raw = response.read(limit + 1)
    if len(raw) > limit:
        raise ValueError('Download exceeds declared bound')
    return raw


def prepare(destination):
    destination = Path(destination).resolve()
    destination.mkdir(parents=True, exist_ok=True)
    records = []
    for key, name, license_name in FILES:
        params = urllib.parse.urlencode({'action': 'query', 'format': 'json', 'prop': 'imageinfo',
            'iiprop': 'url|extmetadata', 'iiurlwidth': 1280, 'titles': 'File:' + name})
        metadata_raw = fetch('https://commons.wikimedia.org/w/api.php?' + params, 200_000)
        metadata = json.loads(metadata_raw)
        page = next(iter(metadata['query']['pages'].values()))
        info = page['imageinfo'][0]
        details = info['extmetadata']
        value = lambda key: html.unescape(re.sub('<[^>]+>', '', details.get(key, {}).get('value', '')))
        if value('LicenseShortName') != license_name:
            raise ValueError('Unexpected image license; review required: ' + name)
        url = info.get('thumburl', info['url'])
        path = destination / (key + '.jpg')
        raw = fetch(url, 3_000_000) if not path.exists() else path.read_bytes()
        with Image.open(io.BytesIO(raw)) as image:
            if image.format != 'JPEG' or getattr(image, 'n_frames', 1) != 1:
                raise ValueError('Expected a static JPEG')
            dimensions = [image.width, image.height]
            image.verify()
        path.write_bytes(raw)
        evidence = destination / (key + '.source.json')
        evidence.write_bytes(metadata_raw)
        records.append({'id': key, 'filename': path.name, 'source_url': info['descriptionurl'],
            'download_url': url, 'original_url': info['url'], 'license': license_name,
            'license_url': value('LicenseUrl'), 'author': value('Artist'),
            'source_metadata': evidence.name, 'source_metadata_sha256': hashlib.sha256(metadata_raw).hexdigest(),
            'sha256': hashlib.sha256(raw).hexdigest(), 'bytes': len(raw), 'dimensions': dimensions,
            'changes': 'Wikimedia 1280px thumbnail; no local crop, mirror or content edit',
            'family': 'commons:' + str(page['pageid']), 'use': 'local controlled workflow experience',
            'external_model_transmission': 'NOT_AUTHORIZED', 'gold_status': 'NOT_HUMAN_CONFIRMED'})
        print(key, license_name, len(raw), dimensions)
    (destination / 'sources.json').write_bytes(json.dumps(records, ensure_ascii=False, indent=2).encode('utf-8'))
    return records


if __name__ == '__main__':
    prepare(sys.argv[1])
