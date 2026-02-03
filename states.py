from aiogram.fsm.state import State, StatesGroup

class DepositState(StatesGroup):
    waiting_for_screenshot = State()
    waiting_for_xbet_id = State()
