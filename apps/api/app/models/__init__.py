from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    pass


from app.models.user import (
    User, TrustScoreEvent, Referral, Follow, SquadMember, EsportsStats,
    SquadRequest, Complaint, HostApplication, UserCosmetic, HostRating, HostReview,
)
from app.models.match import (
    Match, MatchEscrowTransaction, MatchParticipant, MatchPlayer, TournamentBracket,
)
from app.models.wallet import (
    AddBalanceRequest, WithdrawalRequest, HostEarning, PlatformEarning,
)
from app.models.group import (
    Group, GroupMember, GroupMessage, GroupJoinRequest,
)
from app.models.auction import (
    Auction, AuctionTeam, AuctionPlayer, AuctionBid, AuctionResult,
)
from app.models.social import (
    Post, PostLike, PostComment, PostMention,
    Message, MessageReaction, MessageRequest,
    Notification, PushSubscription,
)
from app.models.store import (
    Game, GameMode,
)

__all__ = [
    "Base",
    "User", "TrustScoreEvent", "Referral", "Follow", "SquadMember", "EsportsStats",
    "SquadRequest", "Complaint", "HostApplication", "UserCosmetic", "HostRating", "HostReview",
    "Match", "MatchEscrowTransaction", "MatchParticipant", "MatchPlayer", "TournamentBracket",
    "AddBalanceRequest", "WithdrawalRequest", "HostEarning", "PlatformEarning",
    "Group", "GroupMember", "GroupMessage", "GroupJoinRequest",
    "Auction", "AuctionTeam", "AuctionPlayer", "AuctionBid", "AuctionResult",
    "Post", "PostLike", "PostComment", "PostMention",
    "Message", "MessageReaction", "MessageRequest",
    "Notification", "PushSubscription",
    "Game", "GameMode",
]
