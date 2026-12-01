"""Create an offline, portable showcase with freshly generated local accounts."""
import argparse
import json
from pathlib import Path
import shutil
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from samplecraft import admin, release_showcase
from samplecraft.core import WorkflowError
from samplecraft.store import CollaborativeWorkspace


def setup(output):
    output = Path(output).resolve()
    if not output.is_relative_to(ROOT / '.local'):
        raise WorkflowError('展示库和随机账号仅允许保存到本项目.local目录内')
    if output.exists():
        raise WorkflowError('目标目录已存在；请选择全新目录，不覆盖旧账号或工作记录')
    manifest_path = ROOT / 'docs/data/showcase-december-v1.json'
    manifest = json.loads(manifest_path.read_bytes())
    # Validate destination and packaged source paths before creating any files.
    copies = []
    for batch in manifest['batches']:
        for case in batch['cases']:
            source = case['source']
            folder = (output / 'images' / source['relative_directory']).resolve()
            if not folder.is_relative_to(output / 'images'):
                raise WorkflowError('素材目录超出展示目录')
            for name, base in ((source['filename'], ROOT / 'samplecraft/static/release-images'),
                               (source['source_metadata'], ROOT / 'docs/data/release-image-provenance')):
                if Path(name).name != name or not (base / name).is_file():
                    raise WorkflowError('归档素材缺失或文件名无效')
                copies.append((base / name, folder / name))
    output.mkdir(parents=True)
    for source, target in copies:
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
    accounts = CollaborativeWorkspace(output / 'accounts.sqlite3')
    _, roster = admin.demo(accounts)
    workspace, pack = release_showcase.create(output / 'workspace.sqlite3', accounts.database,
                                             manifest_path, output / 'images')
    (output / 'accounts.json').write_bytes(json.dumps(roster, ensure_ascii=False, indent=2).encode('utf-8'))
    (output / 'pack.json').write_bytes(json.dumps(pack, ensure_ascii=False, indent=2).encode('utf-8'))
    release_showcase.freeze(workspace, pack, output / 'snapshot')
    return pack, roster


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, default=ROOT / '.local/open-source-demo')
    args = parser.parse_args()
    try:
        pack, roster = setup(args.out)
    except (WorkflowError, OSError, ValueError) as exc:
        parser.exit(1, str(exc) + '\n')
    print('已生成独立展示库：' + str(args.out.resolve() / 'workspace.sqlite3'))
    print('10批 / 120条图文记录 / 24张不同CC0照片；模型调用0')
    print('账号密码仅保存在本机 ' + str(args.out.resolve() / 'accounts.json'))
    labels = {'operations': '数据运营负责人', 'production': '数据标注专员', 'qa': '数据质检专员',
              'model': '模型评测人员', 'project_admin': '项目管理员', 'platform_admin': '平台管理员'}
    for index, person in enumerate(roster, 1):
        print(f"{index}. {labels[person['role']]} | {person['username']} | {person['password']}")
    print('使用上述数据库启动 samplecraft.start 后，打开 /#welcome 或 /#login。')


if __name__ == '__main__':
    main()
