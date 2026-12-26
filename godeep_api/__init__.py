"""Go Deep backend API — mock recreation of the services the game expects.

Replaces (functionally, not wire-compatibly):
- Oculus Platform SDK: auth, users, friends, entitlements
- Photon Fusion matchmaking: lobbies, join tokens, region routing
- VoicePatrol: voice moderation / reports
- Addressables: asset bundle manifest and downloads
- Game backend: player save data, inventory, leaderboards, telemetry
"""
__version__ = "0.1.0"
