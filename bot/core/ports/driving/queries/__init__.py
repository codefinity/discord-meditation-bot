"""Queries: driving ports for the use cases that only read.

A query never changes Discord, the database or what the bot says, so it is
safe to run at any time, for example every few seconds to redraw a timer.
Queries read through MeditationReadStore, the read side.
"""
