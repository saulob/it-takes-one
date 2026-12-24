"""Regression checks for the solo lobby and character select.

The lobby is native. The model below holds what the scripts can observe (slots, identities, the input each identity
takes, the lobby owner) and runs Python ports of the original CharacterSelectWidget input handlers and of the mod's
ItoLobby functions. The layouts cover what the real runs showed: on PC the lobby owner is not necessarily the human's
member identity, so the owner and the slot order are varied, and so is which identity takes the pressed device.
A passing model is not proof of runtime behaviour; it pins the decisions the scripts make for each layout.
"""
import re
import unittest

from helpers import REAL_GAME, ROOT, patcher

MOD = ROOT / "mod"
SOLO = (MOD / "Script" / "ItTakesOne" / "ItoSolo.as").read_text(encoding="utf-8")
LOG = (MOD / "Script" / "ItTakesOne" / "ItoLog.as").read_text(encoding="utf-8")
PATCHES = MOD / "patches" / "Rice" / "MainMenu"
ORIGINAL = REAL_GAME / "Nuts" / "Script" / "Rice" / "MainMenu" / "CharacterSelectWidget.as"
MAY, CODY, MAX = "May", "Cody", None
KEYBOARD, PAD = 0, 1


def function_body(text: str, signature: str) -> str:
    start = text.index(signature)
    open_brace = text.index("{", start)
    depth = 0
    for index in range(open_brace, len(text)):
        depth += {"{": 1, "}": -1}.get(text[index], 0)
        if depth == 0:
            return text[open_brace:index + 1]
    raise AssertionError(f"unbalanced body for {signature}")


def patched_widget() -> str:
    original, _ = patcher.decode_script(ORIGINAL.read_bytes())
    return patcher.apply(original, (PATCHES / "CharacterSelectWidget.as.diff").read_text(encoding="utf-8"))


class Identity:
    def __init__(self, name, inputs, player_name="Saulo"):
        self.name, self.inputs, self.player_name = name, set(inputs), player_name

    def takes(self, controller):
        return controller in self.inputs


class Member:
    def __init__(self, identity=None):
        self.identity, self.choice, self.ready = identity, MAX, False


class Lobby:
    """Native lobby: two slots, an owner object, local network, synchronous setters."""

    def __init__(self, human, owner=None, local=True, companion_slot=1, refuse_new=False):
        self.slots = [Member(), Member()]
        self.slots[1 - companion_slot].identity = human
        self.owner = owner or human
        self.local = local
        self.companion_slot = companion_slot
        self.refuse_new = refuse_new
        self.started = False
        self.state = "ChapterSelect"
        self.calls = []
        self.created = []

    def is_member(self, identity):
        return identity is not None and any(m.identity is identity for m in self.slots)

    def member(self, identity):
        return next((m for m in self.slots if identity is not None and m.identity is identity), None)

    def identities(self):
        return len([m for m in self.slots if m.identity is not None])

    def chosen(self, identity):
        member = self.member(identity)
        return member.choice if member else MAX

    def is_ready(self, identity):
        member = self.member(identity)
        return bool(member and member.ready)

    def identity_for_input(self, controller):
        return next((m.identity for m in self.slots if m.identity is not None and m.identity.takes(controller)), None)

    def select(self, identity, choice):
        self.calls.append(("select", identity.name, choice))
        member = self.member(identity)
        if member:
            member.choice = choice

    def set_ready(self, identity, value):
        self.calls.append(("ready", identity.name, value))
        member = self.member(identity)
        if member and (member.choice is not MAX or not value):
            member.ready = value

    def add_local_player(self, controller):
        self.calls.append(("add_player", controller))
        if self.refuse_new or any(i.takes(controller) for i in self.created):
            return None
        identity = Identity(f"Companion{len(self.created)}", {controller})
        self.created.append(identity)
        self.slots[self.companion_slot].identity = identity
        return identity

    def add_local_identity(self, identity):
        self.calls.append(("add_identity", identity.name))
        free = next(m for m in self.slots if m.identity is None)
        free.identity = identity

    def all_ready(self):
        return all(m.identity is not None and m.ready for m in self.slots)


class Cards:
    def __init__(self):
        self.visible = {"owner": True, "joiner": True}


class Mod:
    """Ports of ItoLobby; names follow the AngelScript functions."""

    def __init__(self, solo=True, forced=False):
        self.solo, self.forced = solo, forced
        self.companion = None
        self.add_failed = False
        self.readd_requested = False
        self.membership_ticks = 0
        self.tracked = None
        self.stage = "waiting"
        self.stage_ticks = 0
        self.hidden = None
        self.session = False
        self.slot_cvar = -1

    def track(self, lobby):
        if lobby is self.tracked:
            return
        self.tracked = lobby
        self.add_failed = self.readd_requested = False
        self.membership_ticks = 0
        self.stage, self.stage_ticks = "waiting", 0

    def is_solo_lobby(self, lobby):
        return lobby is not None and lobby.local and self.solo

    def find_companion(self, lobby):
        if not self.is_solo_lobby(lobby) or self.companion is None or not lobby.is_member(self.companion):
            return None
        return self.companion

    def find_human(self, lobby):
        companion = self.find_companion(lobby)
        if companion is None:
            return None
        return next((m.identity for m in lobby.slots if m.identity is not None and m.identity is not companion), None)

    def is_solo_input(self, lobby):
        return self.find_human(lobby) is not None

    def free_controller(self, lobby):
        for controller in range(7, 0, -1):
            if not any(m.identity is not None and m.identity.takes(controller) for m in lobby.slots):
                return controller
        return -1

    def add_companion(self, lobby):
        if self.companion is not None and not self.readd_requested:
            self.readd_requested = True
            self.membership_ticks = 0
            lobby.add_local_identity(self.companion)
            return
        if self.companion is not None:
            self.membership_ticks += 1
            if self.membership_ticks < 60:
                return
        controller = self.free_controller(lobby)
        if controller < 0:
            self.add_failed = True
            return
        companion = lobby.add_local_player(controller)
        if companion is None:
            self.add_failed = True
            return
        self.companion = companion
        self.readd_requested = True

    def update_chapter_select(self, lobby, join_in_progress=False):
        self.track(lobby)
        if not self.solo or not lobby.local:
            self.session = False
            return
        if self.find_companion(lobby) is None and not self.add_failed and not join_in_progress and lobby.identities() == 1:
            self.add_companion(lobby)
        companion = self.find_companion(lobby)
        if companion is not None:
            self.slot_cvar = next(i for i, m in enumerate(lobby.slots) if m.identity is companion)
        self.session = companion is not None or self.forced

    def update_cards(self, lobby, cards):
        if not self.is_solo_lobby(lobby) or (self.add_failed and self.find_companion(lobby) is None):
            if self.hidden:
                cards.visible[self.hidden] = True
            self.hidden = None
            return
        companion = self.find_companion(lobby)
        slot = next((i for i, m in enumerate(lobby.slots) if companion is not None and m.identity is companion), -1)
        card = "owner" if slot == 0 else "joiner"
        if self.hidden and self.hidden != card:
            cards.visible[self.hidden] = True
        self.hidden = card
        cards.visible[card] = False

    def move_solo(self, lobby, controller, left):
        human = self.find_human(lobby)
        if human is None:
            return False
        before = lobby.chosen(human)
        after = next_selection(before, left)
        if after != before:
            lobby.set_ready(human, False)
            lobby.select(human, after)
        return True

    def input_identity(self, lobby, identity):
        human = self.find_human(lobby)
        return identity if human is None else human

    def update_character_select(self, lobby, cards):
        self.track(lobby)
        self.update_cards(lobby, cards)
        companion, human = self.find_companion(lobby), self.find_human(lobby)
        if companion is None or human is None:
            return
        choice, other = lobby.chosen(human), lobby.chosen(companion)
        ready, other_ready = lobby.is_ready(human), lobby.is_ready(companion)
        wanted = opposite(choice)
        if self.stage != "waiting" and (not ready or choice is MAX):
            if other_ready:
                lobby.set_ready(companion, False)
            if other is not MAX:
                lobby.select(companion, MAX)
            self.stage, self.stage_ticks = "waiting", 0
            return
        if self.stage == "waiting":
            if ready and choice is not MAX:
                lobby.select(companion, wanted)
                self.stage, self.stage_ticks = "configuring", 0
        elif self.stage == "configuring":
            if other == wanted:
                lobby.set_ready(companion, True)
                self.stage, self.stage_ticks = "confirming", 0
            else:
                self.stage_ticks += 1
                if self.stage_ticks % 90 == 0:
                    lobby.select(companion, wanted)
        elif self.stage == "confirming":
            if other_ready:
                self.stage = "ready"
            else:
                self.stage_ticks += 1
                if self.stage_ticks % 90 == 0:
                    lobby.set_ready(companion, True)


def opposite(choice):
    return {MAY: CODY, CODY: MAY}.get(choice)


def next_selection(current, left):
    if left:
        return MAX if current == CODY else MAY
    return MAX if current == MAY else CODY


class Widget:
    """Ports of the original CharacterSelectWidget handlers with the mod's patch lines."""

    def __init__(self, lobby, mod, patched=True):
        self.lobby, self.mod, self.patched = lobby, mod, patched
        self.cards = Cards()
        self.want_to_start = False
        self.menu_owner = lobby.owner

    def move(self, controller, left):
        if self.patched and self.mod.move_solo(self.lobby, controller, left):
            return
        for member in self.lobby.slots:
            if member.identity is None:
                continue
            if member.identity.takes(controller):
                new = next_selection(member.choice, left)
                if new != member.choice:
                    self.lobby.set_ready(member.identity, False)
                    self.lobby.select(member.identity, new)

    def key_identity(self, controller):
        identity = self.lobby.identity_for_input(controller)
        return self.mod.input_identity(self.lobby, identity) if self.patched else identity

    def accept(self, controller):
        identity = self.key_identity(controller)
        if identity is None or self.lobby.chosen(identity) is MAX:
            return
        if any(m.identity is not identity and m.identity is not None and m.choice == self.lobby.chosen(identity) and m.ready for m in self.lobby.slots):
            return
        was = self.lobby.is_ready(identity)
        if not was or not self.want_to_start:
            self.lobby.set_ready(identity, not was)

    def back(self, controller):
        identity = self.key_identity(controller)
        if identity is not None and self.lobby.chosen(identity) is not MAX and self.lobby.is_ready(identity) and not self.want_to_start:
            self.lobby.set_ready(identity, False)
            return
        if self.menu_owner.takes(controller) or (self.patched and self.mod.is_solo_input(self.lobby)):
            self.lobby.state = "ChapterSelect"

    def tick(self, ticks=1):
        for _ in range(ticks):
            if self.lobby.state == "CharacterSelect":
                if self.patched:
                    self.mod.update_character_select(self.lobby, self.cards)
                if self.lobby.all_ready() and not self.lobby.started:
                    self.lobby.started = True
            else:
                self.mod.update_chapter_select(self.lobby)
                if self.patched:
                    self.mod.update_cards(self.lobby, self.cards)


def human_identity(inputs=(KEYBOARD, PAD, -1)):
    return Identity("Human", inputs)


LAYOUTS = {
    "owner is the human member": dict(owner_is_member=True, companion_slot=1, human_inputs=(KEYBOARD, PAD, -1)),
    "owner is a separate identity object": dict(owner_is_member=False, companion_slot=1, human_inputs=(KEYBOARD, PAD, -1)),
    "companion in slot 0": dict(owner_is_member=True, companion_slot=0, human_inputs=(KEYBOARD, PAD, -1)),
    "human takes no input from the pressed device": dict(owner_is_member=False, companion_slot=1, human_inputs=()),
}


def make(layout, solo=True, refuse_new=False, local=True):
    human = human_identity(layout["human_inputs"])
    owner = human if layout["owner_is_member"] else Identity("Owner", (KEYBOARD, PAD, -1))
    lobby = Lobby(human, owner=owner, local=local, companion_slot=layout["companion_slot"], refuse_new=refuse_new)
    widget = Widget(lobby, Mod(solo=solo))
    return lobby, widget, human


def enter_character_select(widget):
    widget.tick(3)
    widget.lobby.state = "CharacterSelect"
    widget.tick(2)


def layouts(test):
    def wrapper(self):
        for name, layout in LAYOUTS.items():
            with self.subTest(layout=name):
                test(self, layout)
    return wrapper


class LobbyEntryTests(unittest.TestCase):
    @layouts
    def test_second_card_is_hidden_from_the_first_tick(self, layout):
        lobby, widget, _ = make(layout)
        lobby.slots[layout["companion_slot"]].identity = None
        widget.mod.update_cards(lobby, widget.cards)
        hidden = [name for name, visible in widget.cards.visible.items() if not visible]
        self.assertEqual(len(hidden), 1)

    @layouts
    def test_the_human_card_stays_and_the_companion_card_is_hidden(self, layout):
        lobby, widget, _ = make(layout)
        widget.tick(3)
        companion_card = "owner" if layout["companion_slot"] == 0 else "joiner"
        human_card = "joiner" if companion_card == "owner" else "owner"
        self.assertFalse(widget.cards.visible[companion_card])
        self.assertTrue(widget.cards.visible[human_card])
        self.assertTrue(widget.mod.session)

    @layouts
    def test_one_companion_is_created_once(self, layout):
        lobby, widget, _ = make(layout)
        widget.tick(200)
        self.assertEqual(len([c for c in lobby.calls if c[0] == "add_player"]), 1)
        self.assertEqual(lobby.identities(), 2)

    def test_companion_creation_failure_keeps_both_cards_and_solo_off(self):
        lobby, widget, _ = make(LAYOUTS["owner is the human member"], refuse_new=True)
        widget.tick(200)
        self.assertEqual(len([c for c in lobby.calls if c[0] == "add_player"]), 1)
        self.assertTrue(all(widget.cards.visible.values()))
        self.assertFalse(widget.mod.session)

    def test_reentry_adds_the_same_companion_back(self):
        lobby, widget, human = make(LAYOUTS["owner is a separate identity object"])
        widget.tick(3)
        companion = widget.mod.companion
        again = Lobby(human, owner=lobby.owner, companion_slot=1)
        again.created = lobby.created
        widget.lobby = again
        widget.tick(3)
        self.assertIs(widget.mod.find_companion(again), companion)
        self.assertEqual([c for c in again.calls if c[0] in ("add_player", "add_identity")], [("add_identity", companion.name)])

    def test_the_old_creation_fails_on_reentry(self):
        lobby, _, human = make(LAYOUTS["owner is the human member"])
        lobby.add_local_player(7)
        again = Lobby(human, companion_slot=1)
        again.created = lobby.created
        self.assertIsNone(again.add_local_player(7))


class SelectionTests(unittest.TestCase):
    @layouts
    def test_both_characters_can_be_selected_and_stay(self, layout):
        for left, expected in ((True, MAY), (False, CODY)):
            lobby, widget, human = make(layout)
            enter_character_select(widget)
            widget.move(KEYBOARD, left)
            widget.tick(60)
            self.assertEqual(lobby.chosen(human), expected)
            self.assertIs(lobby.chosen(widget.mod.companion), MAX)

    @layouts
    def test_the_slider_moves_freely_with_keyboard_and_pad(self, layout):
        lobby, widget, human = make(layout)
        enter_character_select(widget)
        path = []
        for controller, left in ((KEYBOARD, True), (PAD, False), (PAD, False), (KEYBOARD, True), (KEYBOARD, True)):
            widget.move(controller, left)
            widget.tick(5)
            path.append(lobby.chosen(human))
        self.assertEqual(path, [MAY, MAX, CODY, MAX, MAY])

    @layouts
    def test_the_companion_never_takes_the_human_input(self, layout):
        lobby, widget, human = make(layout)
        enter_character_select(widget)
        companion = widget.mod.companion
        companion.inputs |= {KEYBOARD, PAD}
        widget.move(KEYBOARD, True)
        widget.tick(5)
        self.assertEqual((lobby.chosen(human), lobby.chosen(companion)), (MAY, MAX))
        self.assertEqual([c for c in lobby.calls if c[0] in ("select", "ready") and c[1] == companion.name], [])

    def test_identities_with_the_same_player_name_are_told_apart(self):
        lobby, widget, human = make(LAYOUTS["owner is the human member"])
        enter_character_select(widget)
        widget.mod.companion.player_name = human.player_name
        widget.move(PAD, False)
        widget.tick(3)
        self.assertEqual(lobby.chosen(human), CODY)


class ConfirmationTests(unittest.TestCase):
    @layouts
    def test_confirm_assigns_and_confirms_the_companion_and_starts(self, layout):
        for left, mine, theirs in ((True, MAY, CODY), (False, CODY, MAY)):
            lobby, widget, human = make(layout)
            enter_character_select(widget)
            widget.move(KEYBOARD, left)
            widget.tick(5)
            self.assertEqual([c for c in lobby.calls if c[0] in ("select", "ready") and c[1] != human.name], [])
            widget.accept(PAD)
            widget.tick(10)
            self.assertEqual((lobby.chosen(human), lobby.chosen(widget.mod.companion)), (mine, theirs))
            self.assertTrue(lobby.is_ready(widget.mod.companion))
            self.assertTrue(lobby.started)

    @layouts
    def test_each_companion_setter_is_called_once(self, layout):
        lobby, widget, human = make(layout)
        enter_character_select(widget)
        widget.move(KEYBOARD, False)
        widget.accept(KEYBOARD)
        widget.tick(300)
        name = widget.mod.companion.name
        self.assertEqual(len([c for c in lobby.calls if c[0] == "select" and c[1] == name]), 1)
        self.assertEqual(len([c for c in lobby.calls if c[0] == "ready" and c[1] == name]), 1)

    @layouts
    def test_cancel_releases_the_companion_and_back_returns(self, layout):
        lobby, widget, human = make(layout)
        enter_character_select(widget)
        widget.move(KEYBOARD, False)
        widget.accept(KEYBOARD)
        widget.tick(2)
        lobby.started = False
        widget.back(KEYBOARD)
        widget.tick(3)
        self.assertFalse(lobby.is_ready(human))
        self.assertEqual((lobby.chosen(widget.mod.companion), lobby.is_ready(widget.mod.companion)), (MAX, False))
        widget.back(KEYBOARD)
        self.assertEqual(lobby.state, "ChapterSelect")


class PreviousImplementationTests(unittest.TestCase):
    """The B9D624 and F3A782 rules, run on the layout the real runs pointed to."""

    def owner_based_companion(self, lobby):
        return next((m.identity for m in lobby.slots if m.identity is not None and m.identity is not lobby.owner), None)

    def test_b9d624_skips_the_human_when_the_owner_is_another_object(self):
        lobby, widget, human = make(LAYOUTS["owner is a separate identity object"])
        enter_character_select(widget)
        self.assertIs(self.owner_based_companion(lobby), human)
        for member in lobby.slots:
            if member.identity is None or member.identity is self.owner_based_companion(lobby):
                continue
            if member.identity.takes(KEYBOARD):
                lobby.select(member.identity, MAY)
        self.assertIs(lobby.chosen(human), MAX)

    def test_f3a782_reset_the_human_to_the_centre(self):
        lobby, widget, human = make(LAYOUTS["owner is a separate identity object"])
        enter_character_select(widget)
        lobby.select(human, MAY)
        mirrored = self.owner_based_companion(lobby)
        lobby.select(mirrored, opposite(lobby.chosen(lobby.owner)))
        self.assertIs(lobby.chosen(human), MAX)


class CooperativeTests(unittest.TestCase):
    def test_solo_off_runs_the_original_handlers(self):
        human = human_identity((KEYBOARD,))
        second = Identity("Second", (PAD,))
        lobby = Lobby(human, companion_slot=1)
        lobby.slots[1].identity = second
        widget = Widget(lobby, Mod(solo=False))
        enter_character_select(widget)
        widget.move(KEYBOARD, True)
        widget.move(PAD, False)
        widget.accept(KEYBOARD)
        widget.tick(5)
        self.assertEqual((lobby.chosen(human), lobby.chosen(second)), (MAY, CODY))
        self.assertFalse(lobby.started)
        widget.accept(PAD)
        widget.tick(2)
        self.assertTrue(lobby.started)
        self.assertEqual([c for c in lobby.calls if c[0].startswith("add")], [])
        self.assertTrue(all(widget.cards.visible.values()))

    def test_online_lobby_is_untouched(self):
        lobby, widget, _ = make(LAYOUTS["owner is the human member"], local=False)
        widget.tick(30)
        self.assertEqual(lobby.calls, [])
        self.assertTrue(all(widget.cards.visible.values()))


class ScriptTests(unittest.TestCase):
    def test_companion_is_the_identity_the_mod_created(self):
        body = function_body(SOLO, "UHazePlayerIdentity FindCompanion(")
        self.assertIn("State.CompanionIdentity", body)
        self.assertIn("Lobby.IsMember(State.CompanionIdentity)", body)
        self.assertNotIn("LobbyOwner", body)
        self.assertNotIn("LobbyOwner", function_body(SOLO, "UHazePlayerIdentity FindHuman("))
        self.assertNotIn("LobbyOwner", function_body(SOLO, "void UpdateCharacterSelect("))

    def test_lobby_change_keeps_the_companion_identity(self):
        self.assertNotIn("CompanionIdentity = nullptr", function_body(SOLO, "void TrackLobby("))
        add = function_body(SOLO, "void AddCompanion(")
        self.assertLess(add.index("Menu_AddLocalIdentityToLobby(State.CompanionIdentity)"), add.index("Menu_AddLocalPlayerToLobby"))

    def test_move_solo_matches_the_original_slider(self):
        body = function_body(SOLO, "EHazePlayer NextSelection(")
        self.assertIn("Current == EHazePlayer::Cody ? EHazePlayer::MAX : EHazePlayer::May", body)
        self.assertIn("Current == EHazePlayer::May ? EHazePlayer::MAX : EHazePlayer::Cody", body)
        move = function_body(SOLO, "bool MoveSolo(")
        self.assertLess(move.index("Menu_LobbySetReady(Human, false)"), move.index("Menu_LobbySelectPlayer(Human, After)"))
        for left in (True, False):
            for current in (MAY, MAX, CODY):
                self.assertEqual(next_selection(current, left), original_slider(current, left))

    def test_patch_routes_every_character_select_input_to_the_human(self):
        if not ORIGINAL.is_file():
            self.skipTest("game not installed")
        text = patched_widget()
        move = function_body(text, "void MoveSelection(")
        self.assertLess(move.index("ItoLobby::MoveSolo(Lobby, ControllerId, bMoveLeft)"), move.index("for (auto& Member"))
        self.assertNotIn("IsSoloCompanionIdentity", move)
        self.assertIn('ItoLobby::InputIdentity(Lobby, KeyIdentityInLobby, ControllerId, "confirm")', function_body(text, "void ToggleReady("))
        self.assertIn("|| ItoLobby::IsSoloInput(Lobby)", function_body(text, "FEventReply OnKeyDown("))
        self.assertEqual(text.count("!Member.Identity.TakesInputFromControllerId(-1) && !ItoLobby::IsSoloInput(Lobby)"), 3)
        self.assertIn("ItoLobby::UpdateCharacterSelect(Lobby, GetLobbyOwnerWidget(), GetLobbyJoinerWidget());", text)

    def test_patches_only_widen_original_lines(self):
        for name in ("CharacterSelectWidget.as", "ChapterSelectWidget.as"):
            with self.subTest(name=name):
                self.assertEqual(patcher.is_extension_only((PATCHES / f"{name}.diff").read_text(encoding="utf-8")), [])
        self.assertIn("ItoLobby::UpdateChapterSelectCard(Lobby, GetLobbyOwnerWidget(), GetLobbyJoinerWidget());",
                      (PATCHES / "ChapterSelectWidget.as.diff").read_text(encoding="utf-8"))

    def test_original_flow_the_model_ports(self):
        if not ORIGINAL.is_file():
            self.skipTest("game not installed")
        original, _ = patcher.decode_script(ORIGINAL.read_bytes())
        move = function_body(original, "void MoveSelection(")
        self.assertIn("Member.Identity.TakesInputFromControllerId(ControllerId)", move)
        toggle = function_body(original, "void ToggleReady(")
        self.assertIn("Lobby.GetIdentityForInput(ControllerId)", toggle)
        self.assertIn("bOtherPlayerReadyHere", toggle)
        self.assertIn("Lobby.IsOkayToStartGame() && AreAllPlayersReady() && !Lobby.HasGameStarted()", function_body(original, "void Tick("))
        lobby_widget, _ = patcher.decode_script((ORIGINAL.parent / "LobbyWidget.as").read_bytes())
        self.assertIn("MemberWidget.Identity = Lobby.LobbyMembers[0].Identity;", lobby_widget)
        self.assertIn("MemberWidget.Identity = Lobby.LobbyMembers[1].Identity;", lobby_widget)

    def test_diagnostics_cover_the_investigation(self):
        for needle in ('"Input", "move "', "GetIdentityForInput(ControllerId)", "InputMask(Identity)", '"Identity", Reason + ": owner "',
                       "solo session off: ", "start conditions: ", "created on controller", "back to the lobby", "level load start"):
            self.assertIn(needle, SOLO)


def original_slider(current, left):
    if left:
        return {MAY: MAY, MAX: MAY, CODY: MAX}[current]
    return {MAY: MAX, CODY: CODY, MAX: CODY}[current]


if __name__ == "__main__":
    unittest.main()
