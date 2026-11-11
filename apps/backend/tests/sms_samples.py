"""Test messages shaped like the real ones, with made-up names, numbers and ids."""


def cbe_bank(amount="5.00", account="1**7537", name="Abebe Kebede Tesfaye", token="aBcD1234eFgH5678iJkL"):
    return (
        f"Dear Test Owner You have received ETB {amount} from account {account} ({name}) "
        f"to your account 1**9029. Your current balance is ETB 1,002.32. Thanks for Banking with CBE. "
        f"https://mbreciept.cbe.com.et/v2-{token} for feedback: https://forms.gle/abcdefgh"
    )


def cbe_birr(amount="5.00", txn="DJK12AB345C", name="abebe kebede tesfaye", phone="0911000001", when="24/10/26 20:53"):
    return (
        f"Dear TESTOWNER, you received {amount}Br. from {phone} - {name} on {when},Txn ID {txn}."
        f"Your CBE Birr account balance is 1,000.00Br. Thank you! For invoice "
        f"https://cbepay1.cbe.com.et/aureceipt?TID={txn}&PH=0900000000"
    )


def telebirr_received(amount="5.00", txn="DKX12ABC3D", when="2026-10-24 13:40:05", source="Commercial Bank of Ethiopia"):
    return (
        f"Dear Test Owner,\nYou have received ETB {amount} by transaction number {txn} on {when} "
        f"from {source} to your telebirr Account 251900000000 - Test Owner Name. "
        f"Your current balance is ETB 507.66.\nThank you for using telebirr\nEthio telecom"
    )


def telebirr_recharge():
    """Money going OUT (airtime purchase). Must never be treated as a payment."""
    return (
        "Dear Test Owner \nYou have recharged ETB 250.00 airtime for 900000000 on 09/11/2026 19:42:56. "
        "Your transaction number is DKX99ZZZ9Z. Your current balance is ETB 104.66. "
        "To download your payment information please click this link: "
        "https://transactioninfo.ethiotelecom.et/receipt/DKX99ZZZ9Z\n"
        "For any support and information related to telebirr service\nSend SMS to 126 or Contact us via\n"
        "Telegram: https://t.me/telebirr \nThank you for using telebirr\nEthio telecom"
    )


OTP = "Your CBE verification code is 482913. Never share it with anyone."
