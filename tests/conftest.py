"""Offline test harness: a fake chat.google.com behind httpx.MockTransport."""

import base64
import json
from collections.abc import Callable
from urllib.parse import parse_qs

import httpx
import pytest

from googlechat import GoogleChatClient
from googlechat._proto import googlechat_pb2 as gc

COOKIES = {"SID": "sid", "SAPISID": "sapisid", "__Secure-1PSID": "psid"}

REQUEST_TYPES = {
    "paginated_world": gc.PaginatedWorldRequest,
    "list_topics": gc.ListTopicsRequest,
    "list_messages": gc.ListMessagesRequest,
    "search_messages_v2": gc.SearchMessagesV2Request,
    "get_members": gc.GetMembersRequest,
    "list_members": gc.ListMembersRequest,
    "create_topic": gc.CreateTopicRequest,
    "create_message": gc.CreateMessageRequest,
    "edit_message": gc.EditMessageRequest,
    "delete_message": gc.DeleteMessageRequest,
    "create_dm_extended": gc.CreateDmExtendedRequest,
    "create_group": gc.CreateGroupRequest,
    "create_membership": gc.CreateMembershipRequest,
    "update_reaction": gc.UpdateReactionRequest,
    "set_typing_state": gc.SetTypingStateRequest,
    "mark_group_readstate": gc.MarkGroupReadstateRequest,
    "get_user_status": gc.GetUserStatusRequest,
}


def default_world() -> gc.PaginatedWorldResponse:
    """The chat list the tests' ids come from: spaces S1, S2, S7-S9 and DMs D1, D9."""
    world = gc.PaginatedWorldResponse()
    for i, sid in enumerate(["S1", "S2", "S7", "S8", "S9"]):
        world.world_items.add(sort_timestamp=10 - i).group_id.space_id.space_id = sid
    for did in ["D1", "D9"]:
        world.world_items.add(sort_timestamp=1).group_id.dm_id.dm_id = did
    return world


def batch_body(entry: list) -> str:
    """A batchexecute (rt=c) reply body holding one result entry."""
    line = json.dumps([entry])
    return f")]}}'\n\n{len(line)}\n{line}\n"


def mole_page(wiz: dict) -> str:
    return f"<script>window.WIZ_global_data = {json.dumps(wiz)};</script>"


class FakeChat:
    """Records every API call and answers from `replies` (method -> proto or callable)."""

    def __init__(self):
        self.replies: dict[str, object] = {"paginated_world": default_world()}
        self.calls: list[tuple[str, object]] = []  # (method, decoded request)
        self.http_requests: list[httpx.Request] = []
        self.status: dict[str, int] = {}  # method -> forced HTTP status
        self.status_queue: dict[str, list] = {}  # method -> [(status, headers), ...] served first
        self.set_cookies: list[str] = []  # Set-Cookie headers added to every reply
        self.mole_fetches = 0
        self.xsrf = "token-1"
        self.at = "at-1"  # batchexecute token
        self.batch_replies: dict[str, object] = {}  # rpc id -> JSON value or callable(args)
        self.attachment_links: dict[str, str] = {}  # attachment token -> download link
        self.files: dict[str, bytes] = {}  # download link -> file contents
        self.drive_files: dict[str, bytes] = {}  # Drive file id -> contents
        self.drive_too_big: set[str] = set()  # ids answered with the virus-scan page first
        self.uploads: list[tuple[str, dict, bytes]] = []  # (file name, start's params, contents)
        self.upload_link = "https://chat.google.com/uploads?upload_id=u1"
        self.signed_out = False  # /mole/world serves the sign-in page
        self.slept: list[float] = []

    async def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)

    def requests(self, method: str) -> list:
        return [req for m, req in self.calls if m == method]

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.http_requests.append(request)
        path = request.url.path
        extra = [("set-cookie", c) for c in self.set_cookies]
        if path == "/mole/world":
            self.mole_fetches += 1
            wiz = ({"qwAQke": "AccountsSignInUi"} if self.signed_out
                   else {"SMqcke": self.xsrf, "SNlM0e": self.at})
            return httpx.Response(200, text=mole_page(wiz), headers=extra)
        if path == "/_/DynamiteWebUi/data/batchexecute":
            return self._batch(request, extra)
        if path == "/u/0/api/get_attachment_url":
            params = dict(request.url.params)
            self.calls.append(("get_attachment_url", params))
            if forced := self._forced("get_attachment_url"):
                return forced
            url = self.attachment_links.get(params["attachment_token"])
            if url is None:  # what Google answers for an unknown token
                return httpx.Response(204, headers=extra)
            return httpx.Response(200, text=")]}'\n" + json.dumps({"url": url}), headers=extra)
        if request.url.host == "drive.usercontent.google.com":
            return self._drive(request, extra)
        if request.url.host == "chat.usercontent.google.com":
            self.calls.append(("download", str(request.url)))
            if forced := self._forced("download"):
                return forced
            return httpx.Response(200, content=self.files[str(request.url)], headers=extra)
        if path == "/uploads":
            return self._upload(request, extra)
        method = path.removeprefix("/api/")
        decoded = REQUEST_TYPES[method]()
        decoded.ParseFromString(request.content)
        self.calls.append((method, decoded))
        if forced := self._forced(method):
            return forced
        reply = self.replies.get(method)
        if isinstance(reply, Callable):
            reply = reply(decoded)
        return httpx.Response(200, content=reply.SerializeToString() if reply else b"",
                              headers=extra)


    def _drive(self, request: httpx.Request, extra: list) -> httpx.Response:
        """Drive's download URL, like the live one: 404 for an unknown id; a
        too-big file needs the virus-scan page's hidden fields sent back."""
        params = dict(request.url.params)
        self.calls.append(("drive_download", params))
        if forced := self._forced("drive_download"):
            return forced
        file_id = params["id"]
        if file_id not in self.drive_files:
            return httpx.Response(404, html="<title>Error 404 (Not Found)!!1</title>", headers=extra)
        if file_id in self.drive_too_big and params.get("uuid") != "u-1":
            return httpx.Response(200, html=drive_warning_page(file_id), headers=extra)
        return httpx.Response(200, content=self.drive_files[file_id], headers=[
            *extra, ("content-type", "application/octet-stream")])

    def _upload(self, request: httpx.Request, extra: list) -> httpx.Response:
        """File upload: "start" gives the link, "upload, finalize" takes the bytes
        and answers a base64 UploadMetadata (as the clients we took it from read it)."""
        h = request.headers
        start = h["x-goog-upload-command"] == "start"
        step = "upload_start" if start else "upload_put"
        name = dict(h.raw).get(b"X-Goog-Upload-File-Name", b"").decode()
        self.calls.append((step, h))
        if forced := self._forced(step):
            return forced
        if start:
            self._started = (name, dict(request.url.params), h["x-goog-upload-content-type"])
            return httpx.Response(200, headers=[*extra, ("x-goog-upload-status", "active"),
                                                ("x-goog-upload-url", self.upload_link)])
        name, params, content_type = self._started
        self.uploads.append((name, params, request.content))
        meta = gc.UploadMetadata(attachment_token=f"tok-{name}", content_name=name,
                                 content_type=content_type)
        # Field 22, not in our schema: it must come back with the message.
        return httpx.Response(200, headers=extra, content=base64.b64encode(
            meta.SerializeToString() + b"\xb0\x01\x02"))

    def _batch(self, request: httpx.Request, extra: list) -> httpx.Response:
        """batchexecute: one RPC per request. Records (rpc id, decoded args);
        forced statuses use the rpc id as the method name."""
        form = parse_qs(request.content.decode())
        [[[rpc, args, *_]]] = json.loads(form["f.req"][0])
        self.calls.append((rpc, json.loads(args)))
        if forced := self._forced(rpc):
            return forced
        reply = self.batch_replies.get(rpc)
        if isinstance(reply, Callable):
            reply = reply(json.loads(args))
        return httpx.Response(200, text=batch_body(["wrb.fr", rpc, json.dumps(reply), None, None,
                                                    None, "generic"]), headers=extra)

    def _forced(self, method: str) -> httpx.Response | None:
        """A queued or forced status for `method` (an /api/ method or rpc id), if any."""
        if self.status_queue.get(method):
            status, headers = self.status_queue[method].pop(0)
            return httpx.Response(status, headers=headers)
        if method in self.status:
            return httpx.Response(self.status[method])
        return None


@pytest.fixture
def fake() -> FakeChat:
    return FakeChat()


def fake_http(fake: FakeChat) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.MockTransport(fake.handler))


def make_client(fake: FakeChat, **kwargs) -> GoogleChatClient:
    """A client wired to `fake`; retries record their waits instead of sleeping."""
    c = GoogleChatClient(COOKIES, http=fake_http(fake), **kwargs)
    c._transport._sleep = fake.sleep
    return c


@pytest.fixture
async def client(fake: FakeChat):
    async with make_client(fake) as c:
        yield c


def drive_warning_page(file_id: str) -> str:
    """Drive's "can't scan this file for viruses" page, trimmed from a live one."""
    return (
        '<!DOCTYPE html><html><head><title>Google Drive - Virus scan warning</title></head>'
        '<body><p class="uc-warning-caption">Google Drive can\'t scan this file for viruses.</p>'
        '<form id="download-form" action="https://drive.usercontent.google.com/download" '
        'method="get"><input type="submit" id="uc-download-link" value="Download anyway"/>'
        f'<input type="hidden" name="id" value="{file_id}">'
        '<input type="hidden" name="export" value="download">'
        '<input type="hidden" name="authuser" value="0">'
        '<input type="hidden" name="confirm" value="t">'
        '<input type="hidden" name="uuid" value="u-1">'
        '<input type="hidden" name="at" value="AT:1&amp;2"></form></body></html>')
