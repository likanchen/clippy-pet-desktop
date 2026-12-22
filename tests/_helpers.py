# -*- coding: utf-8 -*-
"""测试公共桩：假 Tk 调度器与轮询辅助。各测试文件的 pet() 在此基础上补充属性。"""
import time


class Scheduler:
    """最小主线程调度器替身：支持 after / after_cancel / run。"""

    def __init__(self):
        self.jobs = {}
        self.serial = 0

    def after(self, delay, callback):
        self.serial += 1
        self.jobs[self.serial] = (delay, callback)
        return self.serial

    def after_cancel(self, token):
        self.jobs.pop(token, None)

    def run(self, token):
        _, callback = self.jobs.pop(token)
        callback()


def drain_until(x, predicate, timeout=5.0):
    """不断执行 Scheduler 任务直到 predicate() 为真（模拟主循环泵动）。"""
    deadline = time.time() + timeout
    while time.time() < deadline:
        if predicate():
            return True
        if x.root.jobs:
            x.root.run(next(iter(x.root.jobs)))
        else:
            time.sleep(0.02)
    return predicate()
