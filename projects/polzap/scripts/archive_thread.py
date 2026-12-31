#!/usr/bin/env python3
# SPDX-License-Identifier: CC0-1.0
"""Archive one thread in Google Messages, on the phone plugged in here.

Usage: archive_thread.py THREAD_ID

THREAD_ID is _id in content://mms-sms/conversations?simple=true.

It opens the thread by its number, taps More, then Archive, and waits for the
phone's own `archived` flag. It stops before tapping if anything looks
different, and it refuses groups, and anyone the phone shows by name rather
than by number, so it can't archive your contacts.

>>> phone = _FakePhone(title='(555) 010-0199')
>>> main(['archive_thread.py', '7'], phone.run, phone.sleep, phone.stdout)
>>> print(phone.stdout.getvalue(), end='')
7: archived
>>> phone.taps
['input tap 1006 220', 'input tap 664 987']
"""
import re
from xml.etree.ElementTree import fromstring

MESSAGES = 'com.google.android.apps.messaging'
THREADS = "'content://mms-sms/conversations?simple=true'"
DUMP = '/data/local/tmp/archive-thread.xml'


class Refused(Exception):
    """Something isn't as expected. Says what, never what a message says."""


def digits(text):
    """The last 10 digits, to compare a number with how the phone shows it.

    >>> digits('+15550100199') == digits('(555) 010-0199')
    True
    """
    return re.sub(r'\D', '', text)[-10:]


def center(bounds):
    """
    >>> center('[587,956][741,1018]')
    (664, 987)
    """
    x1, y1, x2, y2 = map(int, re.fullmatch(r'\[(\d+),(\d+)\]\[(\d+),(\d+)\]', bounds).groups())
    return (x1 + x2) // 2, (y1 + y2) // 2


def the_one(screen, attr, value):
    """Where the one Messages control with this exact label is.

    >>> the_one(fromstring(_screen(('text', 'Trash', '[0,0][2,2]'))), 'text', 'Archive')
    Traceback (most recent call last):
      ...
    archive_thread.Refused: 0 controls labeled Archive
    """
    found = [n for n in screen.iter('node')
             if n.get(attr) == value and n.get('package') == MESSAGES]
    if len(found) != 1:
        raise Refused(f'{len(found)} controls labeled {value}')
    return center(found[0].get('bounds'))


class Archiver:
    """Archives threads, and nothing else: its one public method is archive."""

    def __init__(self, run, sleep):
        self.__run = run
        self.__sleep = sleep

    def __shell(self, command):
        done = self.__run(['adb', 'shell', command], capture_output=True, text=True, timeout=30)
        if done.returncode:
            raise Refused(f'adb: exit {done.returncode}')  # its output may quote a text
        return done.stdout

    def __field(self, thread, column):
        out = self.__shell(f"content query --uri {THREADS} --projection {column} --where '_id={thread}'")
        m = re.fullmatch(rf'Row: 0 {column}=([\d ]+)\n', out)
        if not m:
            raise Refused(f'no {column} for thread {thread}')
        return m[1]

    def __number(self, thread):
        recipient = self.__field(thread, 'recipient_ids')
        if ' ' in recipient:
            raise Refused('a group')
        out = self.__shell('content query --uri content://mms-sms/canonical-addresses')
        m = re.search(rf'^Row: \d+ _id={recipient}, address=(\+?\d{{3,15}})$', out, re.M)
        if not m:
            raise Refused("the sender isn't a plain number")
        return m[1]

    def __screen(self):
        return fromstring(self.__shell(f'uiautomator dump {DUMP} >/dev/null && cat {DUMP}; rm -f {DUMP}'))

    def __tap(self, where):
        x, y = where
        self.__shell(f'input tap {x} {y}')
        self.__sleep(2)

    def archive(self, thread):
        """Archive the thread with this id; answer what happened."""
        thread = int(thread)
        if self.__field(thread, 'archived') == '1':
            return 'already archived'
        number = self.__number(thread)
        if 'isKeyguardShowing=true' in self.__shell('dumpsys window'):
            raise Refused('the phone is locked')
        self.__shell(f'am start -a android.intent.action.SENDTO -d smsto:{number} -p {MESSAGES}')
        self.__sleep(3)
        screen = self.__screen()
        titles = [n.get('text') for bar in screen.iter('node')
                  if bar.get('resource-id', '').endswith('top_app_bar_title_row')
                  for n in bar.iter('node') if n.get('text')]
        if len(titles) != 1 or re.search('[^-+() 0-9]', titles[0]) or digits(titles[0]) != digits(number):
            raise Refused("the thread's title isn't its number")
        self.__tap(the_one(screen, 'content-desc', 'More'))
        self.__tap(the_one(self.__screen(), 'text', 'Archive'))
        for _ in range(5):
            if self.__field(thread, 'archived') == '1':
                return 'archived'
            self.__sleep(1)
        raise Refused("tapped Archive, but the flag didn't change")


def main(argv, run, sleep, stdout):
    if len(argv) != 2 or not re.fullmatch('[0-9]{1,9}', argv[1]):
        raise SystemExit('usage: archive_thread.py THREAD_ID')
    try:
        result = Archiver(run, sleep).archive(argv[1])
    except Refused as why:
        raise SystemExit(f'{argv[1]}: not archived: {why}')
    print(f'{argv[1]}: {result}', file=stdout)


def _screen(*controls):
    nodes = ''.join(f'<node package="{MESSAGES}" {attr}="{label}" bounds="{at}"/>'
                    for attr, label, at in controls)
    return f'<hierarchy>{nodes}</hierarchy>'


class _FakePhone:
    """One thread, 7.

    >>> def refusal(**how):
    ...     phone = _FakePhone(**how)
    ...     try:
    ...         main(['archive_thread.py', '7'], phone.run, phone.sleep, phone.stdout)
    ...     except SystemExit as why:
    ...         print(why, phone.taps)
    >>> refusal(title='Mom')
    7: not archived: the thread's title isn't its number []
    >>> refusal(title='(555) 010-0142')
    7: not archived: the thread's title isn't its number []
    >>> refusal(title='(555) 010-0199', recipients='3 4')
    7: not archived: a group []
    >>> refusal(title='(555) 010-0199', locked='true')
    7: not archived: the phone is locked []
    >>> refusal(title='(555) 010-0199', item='Unarchive')
    7: not archived: 0 controls labeled Archive ['input tap 1006 220']
    """

    def __init__(self, title, recipients='3', locked='false', item='Archive'):
        from io import StringIO
        self.stdout = StringIO()
        self.taps = []
        self.sleep = lambda _seconds: None
        self.__recipients, self.__locked = recipients, locked
        self.__chat = (f'<hierarchy><node resource-id="x/top_app_bar_title_row"><node text="{title}"/></node>'
                       f'<node package="{MESSAGES}" content-desc="More" bounds="[975,189][1038,252]"/></hierarchy>')
        self.__menu = _screen(('text', item, '[587,956][741,1018]'), ('text', 'Trash', '[587,1082][700,1144]'))

    def run(self, argv, **_options):
        from types import SimpleNamespace
        command = argv[2]
        if command.startswith('input'):
            self.taps.append(command)
        out = ('Row: 0 archived=%d\n' % (len(self.taps) == 2) if '--projection archived' in command else
               f'Row: 0 recipient_ids={self.__recipients}\n' if 'recipient_ids' in command else
               'Row: 0 _id=3, address=+15550100199\n' if 'canonical' in command else
               f'isKeyguardShowing={self.__locked}' if 'dumpsys' in command else
               (self.__menu if self.taps else self.__chat) if 'uiautomator' in command else '')
        return SimpleNamespace(returncode=0, stdout=out)


if __name__ == '__main__':
    def _script_io():
        from subprocess import run
        from sys import argv, stdout
        from time import sleep
        main(argv, run, sleep, stdout)

    _script_io()
