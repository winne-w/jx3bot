from src.infra.qq_compat import get_group_id, is_admin_user

try:
    from nonebot.adapters.onebot.v11 import PrivateMessageEvent
except ImportError:
    PrivateMessageEvent = ()
try:
    from nonebot.adapters.qq.event import C2CMessageCreateEvent
except ImportError:
    C2CMessageCreateEvent = ()


def authorized(event, admins, openids):
    if get_group_id(event) is not None:
        return False
    if isinstance(event, PrivateMessageEvent):
        return is_admin_user(event.user_id, admins or (), ())
    if isinstance(event, C2CMessageCreateEvent):
        return is_admin_user(getattr(getattr(event, "author", None), "user_openid", None),
                             (), openids or ())
    return False
