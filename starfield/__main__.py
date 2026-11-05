import argparse
import os
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description='Starfield Studio local field console')
    parser.add_argument('--host', default='127.0.0.1', help='Use 0.0.0.0 only on your trusted field LAN for iPhone uploads')
    parser.add_argument('--port', type=int, default=8765)
    parser.add_argument('--data-dir', default=os.getenv('STARFIELD_DATA_DIR', '~/.starfield-studio'))
    parser.add_argument('--max-side', type=int, default=2048)
    args = parser.parse_args()
    if not 256 <= args.max_side <= 4096:
        parser.error('--max-side must be between 256 and 4096')
    from .server import create_app
    import uvicorn
    app = create_app(Path(args.data_dir), max_side=args.max_side)
    print(f'\nStarfield Studio: http://127.0.0.1:{args.port}')
    print(f'Access token: {app.state.hub.token}')
    print(f'Originals and results: {app.state.hub.root}\n')
    if args.host == '0.0.0.0':
        print('LAN uploads enabled. Use a trusted private Wi-Fi/hotspot; no port forwarding.')
    uvicorn.run(app, host=args.host, port=args.port, log_level='warning')


if __name__ == '__main__':
    main()
