"""A pretend shell for demo mode. It only prints prepared answers and never runs anything."""
import sys

ANSWERS = {'df -h /': 'Filesystem      Size  Used Avail Use% Mounted on\n/dev/mmcblk0p2   64G   23G   41G  36% /', 'hostname -I': '192.0.2.10', 'uptime -p': 'up 1 week, 5 days, 3 minutes',
           'ls': '\033[1;34mgarden\033[0m  \033[1;34mphotos\033[0m  notes.txt', 'help': 'This is a demo. Try: ls, df -h /, uptime -p, colors'}
print('\033[1;35mBerry Alive demo.\033[0m This is a pretend shell. Nothing you type is run.')
while True:
    try: line = input('\033[1;32mpi@demo\033[0m:\033[1;34m~\033[0m $ ').strip().lstrip('\x15')
    except KeyboardInterrupt: print('^C'); continue
    except (EOFError, UnicodeDecodeError): break
    if line == 'exit': break
    if line == 'colors': print(' '.join(f'\033[48;5;{i}m  \033[0m' for i in range(16)))
    elif line: print(ANSWERS.get(line, f'(demo) This would run: {line}'))
sys.exit(0)
