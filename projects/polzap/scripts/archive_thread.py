#!/usr/bin/env python3
# SPDX-License-Identifier: CC0-1.0
"""Archive one thread in Google Messages, on the phone plugged in here.

Usage: archive_thread.py THREAD_ID

THREAD_ID is _id in content://mms-sms/conversations?simple=true.

Adb is the whole phone. main narrows it to the few things archiving takes,
and Archiver gets only those: see main for the list.

>>> phone = _FakePhone(title='(555) 010-0199')
>>> main(['archive_thread.py', '7'], phone.run, phone.sleep, phone.stdout)
>>> print(phone.stdout.getvalue(), end='')
7: archived
>>> phone.taps
[('1006', '220'), ('664', '987')]
"""
import re
from collections.abc import Callable, Iterable, Mapping
from shlex import join, split
from subprocess import CompletedProcess
from typing import Literal, Protocol, TextIO
from xml.etree.ElementTree import Element, fromstring

type Sleep = Callable[[float], object]
type LabelAttr = Literal['text', 'content-desc']

# What Adb hands out: each runs one command, and takes no more than it says.
type Command = Callable[[], str]
type Query = Callable[[int], str]  # row id -> what `content query` prints
type Tap = Callable[[int, int], object]  # x, y: anywhere on the screen
type Compose = Callable[[str], object]  # a plain phone number

MESSAGES = 'com.google.android.apps.messaging'


class Refused(Exception):
    """Something isn't as expected. Says what, never what a text says."""


class Run(Protocol):
    """subprocess.run, as Adb calls it."""

    def __call__(self, args: list[str], /, *, capture_output: Literal[True], text: Literal[True],
                 timeout: float) -> CompletedProcess[str]: ...


class Adb:
    """A connection to the phone. Every command sent there is in this class.

    What its methods answer holds only the commands it needs, not this.

    >>> adb = Adb(_FakePhone().run)
    >>> _methods(adb), _methods(adb.display()), _methods(adb.table('content://x', ['a'])), _methods(adb.app('x'))
    (['app', 'display', 'table'], ['is_locked'], ['value'], ['button', 'label', 'texting'])
    """

    def __init__(self, run: Run) -> None:
        self.__run = run

    def __shell(self, *words: str) -> str:
        """Run one command there. Words are quoted, so none can add a command."""
        done = self.__run(['adb', 'shell', join(words)], capture_output=True, text=True, timeout=30)
        if done.returncode:
            raise Refused(f'{words[0]}: exit {done.returncode}')  # its output may quote a text
        return done.stdout

    def __dump(self) -> str:
        """The controls on the screen as XML, then a status line.

        It takes exec-out: over adb shell, only the status line comes back.
        But exec-out doesn't pass on the exit status, so check the XML.
        """
        return self.__run(['adb', 'exec-out', 'uiautomator dump /dev/tty'],
                          capture_output=True, text=True, timeout=30).stdout

    def display(self) -> 'Display':
        """Read-only: the state of the display."""
        return Display(lambda: self.__shell('dumpsys', 'window'))

    def table(self, uri: str, columns: Iterable[str]) -> 'Table':
        """Read-only: these columns of one content provider's table."""
        def query(column: str) -> Query:
            return lambda row_id: self.__shell(
                'content', 'query', '--uri', uri, '--projection', column, '--where', f'_id={row_id:d}')

        return Table({column: query(column) for column in columns})

    def app(self, package: str) -> 'App':
        """One app: what it shows, and its buttons."""
        def tap(x: int, y: int) -> None:
            self.__shell('input', 'tap', f'{x:d}', f'{y:d}')

        def compose(number: str) -> None:
            if not re.fullmatch(r'\+?[0-9]{3,15}', number):
                raise Refused("the sender isn't a plain number")
            self.__shell('am', 'start', '-a', 'android.intent.action.SENDTO',
                         '-d', f'smsto:{number}', '-p', package)

        return App(Screen(self.__dump, package), tap, compose)


class Display:
    """The state of the display, read-only."""

    def __init__(self, window: Command) -> None:
        self.__window = window

    def is_locked(self) -> bool:
        """
        >>> Adb(_FakePhone(locked='true').run).display().is_locked()
        True
        """
        m = re.search(r'isKeyguardShowing=(true|false)', self.__window())
        if not m:
            raise Refused("can't tell if the phone is locked")
        return m[1] == 'true'


class Table:
    """Some columns of one table, read-only, a cell at a time."""

    def __init__(self, queries: Mapping[str, Query]) -> None:
        self.__queries = queries

    def value(self, row_id: int, column: str) -> str:
        """
        >>> threads = Adb(_FakePhone().run).table('content://mms-sms/conversations', ['archived'])
        >>> threads.value(7, 'archived')
        '0'
        >>> threads.value(7, 'snippet')
        Traceback (most recent call last):
          ...
        archive_thread.Refused: no access to column snippet
        """
        if column not in self.__queries:
            raise Refused(f'no access to column {column}')
        # canonical-addresses answers _id too, whatever the projection
        m = re.fullmatch(rf'Row: 0 (?:_id={row_id}, )?{column}=(.*)\n', self.__queries[column](row_id))
        if not m:
            raise Refused(f'no {column} for {row_id}')
        return m[1]


class App:
    """One app's part of the screen; each method narrows to one thing in it."""

    def __init__(self, screen: 'Screen', tap: Tap, compose: Compose) -> None:
        self.__screen = screen
        self.__tap = tap
        self.__compose = compose

    def label(self, resource_id: str) -> 'Label':
        """Read-only: the text in one part of the app's screen."""
        return Label(self.__screen, resource_id)

    def button(self, attr: LabelAttr, value: str) -> 'Button':
        """The app's button with this label, wherever it is when pressed."""
        return Button(self.__screen, self.__tap, attr, value)

    def texting(self) -> 'Texting':
        """Opening the app at one number's thread."""
        return Texting(self.__compose)


class Screen:
    """What one app shows now, read-only."""

    def __init__(self, dump: Command, package: str) -> None:
        self.__dump = dump
        self.__package = package

    def controls(self) -> list[Element]:
        """
        >>> Screen(lambda: 'ERROR: could not get idle state.', MESSAGES).controls()
        Traceback (most recent call last):
          ...
        archive_thread.Refused: can't read the screen
        """
        xml, end, _status = self.__dump().rpartition('</hierarchy>')
        if not end:
            raise Refused("can't read the screen")
        return [n for n in fromstring(xml + end).iter('node') if n.get('package') == self.__package]


class Label:
    """The text in one part of the screen, read-only."""

    def __init__(self, screen: Screen, resource_id: str) -> None:
        self.__screen = screen
        self.__resource_id = resource_id

    def text(self) -> str:
        texts = [text for part in self.__screen.controls()
                 if part.get('resource-id', '').split('/')[-1] == self.__resource_id
                 for n in part.iter('node') if (text := n.get('text'))]
        if len(texts) != 1:
            raise Refused(f'{len(texts)} texts in {self.__resource_id}')
        return texts[0]


class Button:
    """One button, found by its label each time: pressing it is all this can do."""

    def __init__(self, screen: Screen, tap: Tap, attr: LabelAttr, value: str) -> None:
        self.__screen = screen
        self.__tap = tap
        self.__attr = attr
        self.__value = value

    def press(self) -> None:
        """
        >>> Adb(_FakePhone().run).app(MESSAGES).button('text', 'Trash').press()
        Traceback (most recent call last):
          ...
        archive_thread.Refused: 0 buttons labeled Trash
        """
        found = [n for n in self.__screen.controls() if n.get(self.__attr) == self.__value]
        if len(found) != 1:
            raise Refused(f'{len(found)} buttons labeled {self.__value}')
        x1, y1, x2, y2 = map(int, re.findall(r'\d+', found[0].get('bounds', '')))
        self.__tap((x1 + x2) // 2, (y1 + y2) // 2)


class Texting:
    """Opens one app at a number's thread. It writes nothing there."""

    def __init__(self, compose: Compose) -> None:
        self.__compose = compose

    def open(self, number: str) -> None:
        """
        >>> Adb(_FakePhone().run).app(MESSAGES).texting().open('MOTHERJ')
        Traceback (most recent call last):
          ...
        archive_thread.Refused: the sender isn't a plain number
        """
        self.__compose(number)


class Archiver:
    """Archives threads. It refuses groups, and anyone shown by name: your contacts."""

    def __init__(self, display: Display, threads: Table, addresses: Table, texting: Texting,
                 title: Label, more: Button, archive: Button, sleep: Sleep) -> None:
        self.__display = display
        self.__threads = threads
        self.__addresses = addresses
        self.__texting = texting
        self.__title = title
        self.__more = more
        self.__archive = archive
        self.__sleep = sleep

    def __is_archived(self, thread: int) -> bool:
        return self.__threads.value(thread, 'archived') == '1'

    def archive(self, thread: int) -> Literal['archived', 'already archived']:
        """Archive the thread with this id; answer what happened."""
        if self.__is_archived(thread):
            return 'already archived'
        recipient = self.__threads.value(thread, 'recipient_ids')
        if not recipient.isdecimal():
            raise Refused('a group')
        number = self.__addresses.value(int(recipient), 'address')
        if self.__display.is_locked():
            raise Refused('the phone is locked')
        self.__texting.open(number)
        self.__sleep(3)
        if not same_number(self.__title.text(), number):
            raise Refused("the thread's title isn't its number")
        self.__more.press()
        self.__sleep(2)
        self.__archive.press()
        for _ in range(5):
            self.__sleep(1)
            if self.__is_archived(thread):
                return 'archived'
        raise Refused("pressed Archive, but the flag didn't change")


def same_number(shown: str, number: str) -> bool:
    """Is this title just the number, however it's punctuated?

    >>> same_number('(555) 010-0199', '+15550100199'), same_number('Mom', '+15550100199')
    (True, False)
    """
    return not re.search('[^-+() 0-9]', shown) and _digits(shown) == _digits(number)


def _digits(text: str) -> str:
    return re.sub(r'\D', '', text)[-10:]


def main(argv: list[str], run: Run, sleep: Sleep, stdout: TextIO) -> None:
    if len(argv) != 2 or not re.fullmatch('[0-9]{1,9}', argv[1]):
        raise SystemExit('usage: archive_thread.py THREAD_ID')
    thread = int(argv[1])

    adb = Adb(run)
    messages = adb.app(MESSAGES)
    archiver = Archiver(
        display=adb.display(),
        threads=adb.table('content://mms-sms/conversations?simple=true', ['archived', 'recipient_ids']),
        addresses=adb.table('content://mms-sms/canonical-addresses', ['address']),
        texting=messages.texting(),
        title=messages.label('top_app_bar_title_row'),
        more=messages.button('content-desc', 'More'),
        archive=messages.button('text', 'Archive'),
        sleep=sleep)
    try:
        result = archiver.archive(thread)
    except Refused as why:
        raise SystemExit(f'{thread}: not archived: {why}')
    print(f'{thread}: {result}', file=stdout)


def _methods(it: object) -> list[str]:
    return [name for name in dir(it) if not name.startswith('_')]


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
    >>> refusal(recipients='3 4')
    7: not archived: a group []
    >>> refusal(locked='true')
    7: not archived: the phone is locked []
    >>> refusal(item='Unarchive')
    7: not archived: 0 buttons labeled Archive [('1006', '220')]
    """

    def __init__(self, title: str = '(555) 010-0199', recipients: str = '3',
                 locked: str = 'false', item: str = 'Archive') -> None:
        from io import StringIO
        self.stdout = StringIO()
        self.taps: list[tuple[str, ...]] = []
        self.sleep: Sleep = lambda _seconds: None
        self.__cells = {'recipient_ids': recipients, 'address': '+15550100199'}
        self.__locked = locked
        self.__chat = (f'<node package="{MESSAGES}" resource-id="x:id/top_app_bar_title_row"><node text="{title}"/></node>'
                       f'<node package="{MESSAGES}" content-desc="More" bounds="[975,189][1038,252]"/>')
        self.__menu = f'<node package="{MESSAGES}" text="{item}" bounds="[587,956][741,1018]"/>'

    def run(self, args: list[str], /, **_options: object) -> CompletedProcess[str]:
        out = self.__dump() if args[1] == 'exec-out' else self.__shell(*split(args[2]))
        return CompletedProcess(args, 0, stdout=out)

    def __dump(self) -> str:
        shown = self.__menu if self.taps else self.__chat
        return f'<hierarchy>{shown}</hierarchy>UI hierchary dumped to: /dev/tty\n'

    def __shell(self, program: str, *args: str) -> str:
        if program == 'input':
            self.taps.append(args[1:])
        if program == 'content':
            column = args[args.index('--projection') + 1]
            cells = {**self.__cells, 'archived': int(len(self.taps) == 2)}
            return f'Row: 0 {"_id=3, " if column == "address" else ""}{column}={cells[column]}\n'
        if program == 'dumpsys':
            return f'isKeyguardShowing={self.__locked}'
        return ''


if __name__ == '__main__':
    def _script_io() -> None:
        from subprocess import run
        from sys import argv, stdout
        from time import sleep
        main(argv, run, sleep, stdout)

    _script_io()
