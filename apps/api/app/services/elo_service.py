def calc_elo_change(rank: int, total_players: int) -> int:
    """Return elo delta based on placement rank out of total_players."""
    if total_players <= 1:
        return 0
    percentile = (total_players - rank) / (total_players - 1)
    if percentile >= 0.9:
        return 50
    elif percentile >= 0.75:
        return 30
    elif percentile >= 0.5:
        return 10
    elif percentile >= 0.25:
        return -10
    elif percentile >= 0.1:
        return -20
    else:
        return -30


def get_tier_from_elo(elo: int) -> str:
    if elo < 1000:
        return "Bronze"
    if elo < 1200:
        return "Silver"
    if elo < 1500:
        return "Gold"
    if elo < 1800:
        return "Platinum"
    if elo < 2100:
        return "Diamond"
    return "Master"


def get_trust_tier(score: int) -> str:
    if score < 300:
        return "Risky"
    if score < 500:
        return "Beginner"
    if score < 700:
        return "Trusted"
    if score < 900:
        return "Veteran"
    return "Elite"


def get_host_badge(matches_hosted: int, avg_rating: float) -> str:
    if matches_hosted < 5:
        return "New Host"
    if avg_rating < 3:
        return "Flagged Host"
    if matches_hosted >= 50 and avg_rating >= 4.8:
        return "Elite Organizer"
    if matches_hosted >= 20 and avg_rating >= 4.5:
        return "Trusted Organizer"
    if matches_hosted >= 5 and avg_rating >= 4:
        return "Verified Organizer"
    return "New Host"
