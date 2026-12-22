"""Create dist/planetary_data_loader.zip, ready for plugins.qgis.org."""
import os
import zipfile

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
NAME = 'planetary_data_loader'


def main():
    """Zip the plugin folder without caches."""
    os.makedirs(os.path.join(ROOT, 'dist'), exist_ok=True)
    target = os.path.join(ROOT, 'dist', NAME + '.zip')
    with zipfile.ZipFile(target, 'w', zipfile.ZIP_DEFLATED) as package:
        for name in sorted(os.listdir(os.path.join(ROOT, NAME))):
            if not name.startswith(('.', '__pycache__')):
                package.write(os.path.join(ROOT, NAME, name), NAME + '/' + name)
    print(os.path.normpath(target))


if __name__ == '__main__':
    main()
