"""Start Nav2 only after the manually anchored transform is available."""

import time
from typing import Any

from nav2_msgs.srv import ManageLifecycleNodes


class LifecycleStarter:
    def __init__(self, node: Any) -> None:
        self.client = node.create_client(
            ManageLifecycleNodes, '/amode_trial/lifecycle_manager/manage_nodes'
        )
        self.future = None
        self.anchor_since = None
        self.ready = False
        self.error = ''

    def tick(self, anchored: bool) -> None:
        if self.ready or self.error:
            return
        now = time.monotonic()
        if self.future is not None:
            if self.future.done():
                try:
                    self.ready = self.future.result().success
                    if not self.ready:
                        self.error = 'Nav2 activation failed; restart the trial'
                except Exception as error:
                    self.error = 'Nav2 lifecycle service failed: ' + str(error)
            return
        if not anchored:
            self.anchor_since = None
            return
        self.anchor_since = self.anchor_since or now
        if now - self.anchor_since > 0.5 and self.client.service_is_ready():
            self.future = self.client.call_async(
                ManageLifecycleNodes.Request(
                    command=ManageLifecycleNodes.Request.STARTUP
                )
            )
