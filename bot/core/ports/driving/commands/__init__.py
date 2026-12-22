"""Commands: driving ports for the use cases that change something.

A command changes Discord, the database or what the bot says in voice, and
returns at most what the caller needs to reply: StartMeditation returns the
new session's ID and channel, and EndAbandonedMeditation the session it ended.
"""
