"""python -m remote_gateway --config FILE {serve,secret,invite,revoke-invite,revoke-user,invites,batch-runs,pause,resume,prune,manager}"""
import argparse
import json
import os
from pathlib import Path
import secrets
import threading
import time

from .config import load
from .store import Store


def main():
    parser = argparse.ArgumentParser(prog='remote_gateway', description=__doc__)
    parser.add_argument('--config', type=Path, required=True)
    commands = parser.add_subparsers(dest='command', required=True)
    commands.add_parser('serve', help='run the gateway')
    commands.add_parser('secret', help='create the secret shared with the harness, once')
    invite = commands.add_parser('invite', help='print a new invite code, once')
    invite.add_argument('--days', type=int, default=14)
    commands.add_parser('invites', help='list invites, without their codes')
    commands.add_parser('emails', help='list the email each person logged in with (operator only)')
    # 11-22 (user): manager membership can only be changed from the command line.
    manager = commands.add_parser('manager').add_subparsers(dest='manager_command', required=True)
    add = manager.add_parser('add');add.add_argument('user', nargs='?', help='email, user id or public name of an existing user')
    add.add_argument('--name', help='create a new administrator account with this public name (no invite needed)')
    for name in ('remove', 'code'):manager.add_parser(name).add_argument('user', help='email, user id or public name')
    manager.add_parser('list')
    log = manager.add_parser('log');log.add_argument('--run');log.add_argument('-n', type=int, default=100)
    for name, field in (('revoke-invite', 'invite'), ('revoke-user', 'user')):commands.add_parser(name).add_argument(field)
    # 11-24 (user): start many runs at once as one person; each goes through the same checks as New run and joins the line.
    batch = commands.add_parser('batch-runs', help='create and queue runs for a user from a JSON list of New run selections')
    batch.add_argument('--user', required=True, help='email, user id or public name')
    batch.add_argument('file', type=Path, help='JSON list of {"selection": {...}} bodies, as the New run page sends')
    commands.add_parser('pause', help='refuse new runs; running ones continue')
    commands.add_parser('resume', help='accept new runs again')
    cleanup = commands.add_parser('prune', help='list old finished run directories; delete only with --delete')
    cleanup.add_argument('--runs-root', type=Path, required=True)
    cleanup.add_argument('--days', type=int)
    cleanup.add_argument('--delete', action='store_true')
    args = parser.parse_args()
    config = load(args.config)
    config.state_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    if args.command == 'serve':
        from .server import create_server
        server = create_server(config)
        threading.Thread(target=server.gateway.loop, args=(threading.Event(),), daemon=True).start()
        print(f'gateway on http://{config.listen_host}:{config.listen_port}/', flush=True)
        server.serve_forever()
    elif args.command == 'secret':
        descriptor = os.open(config.secret_file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)  # Never overwrites: both processes share it.
        with os.fdopen(descriptor, 'w') as stream:stream.write(secrets.token_urlsafe(48))
    elif args.command == 'batch-runs':
        from .policy import Refused
        from .server import Gateway
        gateway = Gateway(config)
        try:user = gateway.store.resolve_user(args.user)
        except ValueError as error:parser.error(str(error))
        if user is None:parser.error('Unknown user: ' + args.user)
        bodies = json.loads(args.file.read_text())
        if not isinstance(bodies, list) or not bodies:parser.error('the file must hold a non-empty JSON list')
        for index, body in enumerate(bodies, 1):
            try:print(json.dumps(dict(n=index, experiment_id=gateway.new_run(user, body))), flush=True)
            except Refused as error:print(json.dumps(dict(n=index, refused=error.code, message=str(error))), flush=True)
            except Exception as error:print(json.dumps(dict(n=index, error=type(error).__name__, message=str(error)[:300])), flush=True)
    elif args.command == 'pause':
        config.pause_file.touch()
    elif args.command == 'resume':
        config.pause_file.unlink(missing_ok=True)
    else:
        store = Store(config.database)
        if args.command == 'manager':
            if args.manager_command == 'list':
                for row in store.managers():print(json.dumps(row))
            elif args.manager_command == 'log':
                if args.n < 1:parser.error('-n must be positive')
                for row in store.manager_actions(args.run, args.n):print(json.dumps(row))
            elif args.manager_command == 'add' and (args.user is None) == (args.name is None):
                parser.error('manager add takes either a user or --name, not both')
            elif args.manager_command == 'add' and args.name is not None:
                # 11-22 (user): the shared administrator account is made here, with no invite.
                from .server import valid_name
                name = valid_name(args.name)
                if not name:parser.error("Use 1-32 letters, numbers, spaces and . _ ' - for the name.")
                user = store.create_manager(name)
                if user is None:parser.error('That name is already taken: ' + name)
                print(f'add: {user} ({name})')
                print(f'administrator code: {store.issue_manager_code(user)}')
            else:
                try:user = store.resolve_user(args.user)
                except ValueError as error:parser.error(str(error))
                if user is None:parser.error('Unknown user: ' + args.user)
                if args.manager_command == 'add':store.add_manager(user)
                elif args.manager_command == 'remove':store.remove_manager(user)
                # 11-22 (user): CLI-only administrator credentials are shown once; rotation ends admin sessions.
                code = store.issue_manager_code(user) if args.manager_command in ('add', 'code') else None
                if args.manager_command == 'code' and code is None:parser.error('Not a manager: ' + user)
                print(f'{args.manager_command}: {user}')
                if code:print(f'administrator code: {code}')
        elif args.command == 'prune':
            from .prune import prune
            try:prune(store, args.runs_root, days=config.retention_days if args.days is None else args.days, delete=args.delete)
            except (ValueError, OSError) as error:parser.error(str(error))
        elif args.command == 'invite':
            invite_id, code = store.create_invite(days=args.days)
            print(f'{invite_id} {code}')
        elif args.command == 'invites':
            for row in store.invites():print(row)
        elif args.command == 'emails':
            for row in store.emails():
                print(f"{row['nickname'] or row['user_id']}\t{row['email']}\tfirst {time.strftime('%Y-%m-%d %H:%M', time.localtime(row['first_seen']))}\tlast {time.strftime('%Y-%m-%d %H:%M', time.localtime(row['last_seen']))}\tcontact {({True: 'yes', False: 'no'}).get(row.get('contact'), '-')}")
        elif args.command == 'revoke-invite':
            print('revoked' if store.revoke_invite(args.invite) else 'no such invite')
        elif args.command == 'revoke-user':
            store.revoke_user(args.user)


if __name__ == '__main__':
    main()
