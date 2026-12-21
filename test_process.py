import asyncio
import sys
import unittest
from pathlib import Path

class ProcessTest(unittest.IsolatedAsyncioTestCase):
    async def run_case(self,decision,expected):
        path=Path(__file__).with_name('away.py')
        proc=await asyncio.create_subprocess_exec(sys.executable,str(path),'check','--local','--timeout','1' if not decision else '30',
            stdin=asyncio.subprocess.PIPE,stdout=asyncio.subprocess.PIPE)
        async with asyncio.timeout(6):
            try:
                while line:=await proc.stdout.readline():
                    if b'Approval required' in line:
                        token=line.split()[-1]
                        if decision:
                            proc.stdin.write(b'/'+decision+b' '+token+b'\n')
                    if expected in line:
                        return
                self.fail('Connection check exited early')
            finally:
                if proc.returncode is None:
                    proc.stdin.write(b'/stop\n')
                    self.assertEqual(await proc.wait(),0)

    async def test_approve(self):
        await self.run_case(b'approve',b'Ran pwd successfully')
    async def test_deny(self):
        await self.run_case(b'deny',b'Command skipped')
    async def test_expire(self):
        await self.run_case(None,b'Command skipped')

    async def test_terminate_pending(self):
        path=Path(__file__).with_name('away.py')
        proc=await asyncio.create_subprocess_exec(sys.executable,str(path),'check','--local',
            stdin=asyncio.subprocess.PIPE,stdout=asyncio.subprocess.PIPE)
        async with asyncio.timeout(6):
            while line:=await proc.stdout.readline():
                if b'Approval required' in line:
                    proc.terminate()
                    self.assertEqual(await proc.wait(),0)
                    return
            self.fail('No approval request')
