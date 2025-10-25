import asyncio
import logging
from aiogram import Bot, Dispatcher, types, F
from aiogram.filters import CommandStart, Command
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton, CallbackQuery
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage

from config import BOT_TOKEN
from database import Database
from questions import QUESTIONS, get_question_by_id, get_total_questions

logging.basicConfig(level=logging.INFO)
bot = Bot(token=BOT_TOKEN)
dp = Dispatcher(storage=MemoryStorage())
db = Database()

class SurveyStates(StatesGroup):
    waiting_for_name = State()
    waiting_for_surname = State()
    waiting_for_answer = State()
    waiting_for_text = State()

@dp.message(CommandStart())
async def start_command(message: types.Message, state: FSMContext):
    session = await db.get_user_session(message.from_user.id)
    if session and session.get("answers") and len(session["answers"]) > 0:
        await message.answer(
            "Вы уже прошли опрос! Ваша анкета сохранена в базе данных.\n"
            "HR специалисты смогут ознакомиться с вашими ответами."
        )
        return
    
    await state.clear()
    await db.clear_user_session(message.from_user.id)
    
    await message.answer(
        "👋 Добро пожаловать в HR опросник!\n\n"
        "Этот бот поможет собрать информацию о кандидатах для HR специалистов.\n"
        "Опрос содержит 20 вопросов и займет около 5-10 минут.\n"
        "⚠️ Внимание: анкету можно отправить только один раз!\n\n"
        "Для начала введите ваше имя:"
    )
    await state.set_state(SurveyStates.waiting_for_name)

@dp.callback_query(F.data == "help")
async def help_callback(callback: CallbackQuery):
    help_text = (
        "📋 Помощь по использованию бота:\n\n"
        "• Используйте кнопки для быстрых ответов\n"
        "• Если нужен свой вариант, выберите 'Свой вариант' и введите текст\n"
        "• Для множественного выбора можно выбрать несколько вариантов\n"
        "• Можно прервать опрос командой /stop\n"
        "• Начать заново командой /start\n\n"
        "Все ответы сохраняются в базе данных для HR специалистов."
    )
    await callback.message.edit_text(help_text, reply_markup=InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="Назад", callback_data="back_to_start")]
    ]))

@dp.callback_query(F.data == "back_to_start")
async def back_to_start(callback: CallbackQuery):
    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="Начать опрос", callback_data="start_survey")],
        [InlineKeyboardButton(text="Помощь", callback_data="help")]
    ])
    await callback.message.edit_text(
        "👋 Добро пожаловать в HR опросник!\n\n"
        "Этот бот поможет собрать информацию о кандидатах для HR специалистов.\n"
        "Опрос содержит 20 вопросов и займет около 5-10 минут.\n\n"
        "Нажмите 'Начать опрос' для продолжения.",
        reply_markup=keyboard
    )

@dp.message(SurveyStates.waiting_for_name)
async def process_name(message: types.Message, state: FSMContext):
    await state.update_data(first_name=message.text)
    await message.answer("Теперь введите вашу фамилию:")
    await state.set_state(SurveyStates.waiting_for_surname)

@dp.message(SurveyStates.waiting_for_surname)
async def process_surname(message: types.Message, state: FSMContext):
    data = await state.get_data()
    first_name = data.get("first_name")
    last_name = message.text
    
    await db.update_user_session(message.from_user.id, 0, {"name": first_name, "surname": last_name}, first_name, last_name)
    await state.clear()
    
    await message.answer(f"Отлично, {first_name} {last_name}! Теперь начинаем опрос.")
    await show_question(message, 1, state)


@dp.callback_query(F.data.startswith("answer_"))
async def handle_choice_answer(callback: CallbackQuery, state: FSMContext):
    data = callback.data.split("_", 2)
    question_id = int(data[1])
    answer = data[2]
    
    session = await db.get_user_session(callback.from_user.id)
    answers = session["answers"] if session else {}
    
    if answer == "Свой вариант":
        await callback.message.edit_text(
            f"Введите свой вариант ответа для вопроса {question_id}:",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="Отмена", callback_data=f"back_to_question_{question_id}")]
            ])
        )
        await state.set_state(SurveyStates.waiting_for_text)
        await state.update_data(current_question=question_id, is_custom=True)
    else:
        answers[str(question_id)] = answer
        await db.update_user_session(callback.from_user.id, question_id + 1, answers)
        await show_question(callback.message, question_id + 1, state)

@dp.callback_query(F.data.startswith("multi_"))
async def handle_multiple_answer(callback: CallbackQuery, state: FSMContext):
    data = callback.data.split("_", 2)
    question_id = int(data[1])
    option = data[2]
    
    session = await db.get_user_session(callback.from_user.id)
    answers = session["answers"] if session else {}
    
    current_answers = answers.get(str(question_id), [])
    if not isinstance(current_answers, list):
        current_answers = []
    
    if option in current_answers:
        current_answers.remove(option)
    else:
        current_answers.append(option)
    
    answers[str(question_id)] = current_answers
    await db.update_user_session(callback.from_user.id, question_id, answers)
    
    keyboard_buttons = []
    for opt in QUESTIONS[question_id - 1]["options"]:
        marker = "☑" if opt in current_answers else "☐"
        keyboard_buttons.append([InlineKeyboardButton(
            text=f"{marker} {opt}", 
            callback_data=f"multi_{question_id}_{opt}"
        )])
    
    keyboard_buttons.append([InlineKeyboardButton(
        text="✅ Завершить выбор", 
        callback_data=f"finish_multi_{question_id}"
    )])
    
    keyboard = InlineKeyboardMarkup(inline_keyboard=keyboard_buttons)
    await callback.message.edit_reply_markup(reply_markup=keyboard)

@dp.callback_query(F.data.startswith("finish_multi_"))
async def finish_multiple_choice(callback: CallbackQuery, state: FSMContext):
    question_id = int(callback.data.split("_")[2])
    
    session = await db.get_user_session(callback.from_user.id)
    answers = session["answers"] if session else {}
    
    await db.update_user_session(callback.from_user.id, question_id + 1, answers)
    await show_question(callback.message, question_id + 1, state)

@dp.callback_query(F.data.startswith("skip_"))
async def skip_question(callback: CallbackQuery, state: FSMContext):
    question_id = int(callback.data.split("_")[1])
    
    session = await db.get_user_session(callback.from_user.id)
    answers = session["answers"] if session else {}
    
    answers[str(question_id)] = "Пропущено"
    await db.update_user_session(callback.from_user.id, question_id + 1, answers)
    await show_question(callback.message, question_id + 1, state)

@dp.callback_query(F.data.startswith("back_to_question_"))
async def back_to_question(callback: CallbackQuery, state: FSMContext):
    question_id = int(callback.data.split("_")[3])
    await show_question(callback.message, question_id, state)

@dp.message(SurveyStates.waiting_for_text)
async def handle_text_answer(message: types.Message, state: FSMContext):
    data = await state.get_data()
    question_id = data.get("current_question")
    is_custom = data.get("is_custom", False)
    
    session = await db.get_user_session(message.from_user.id)
    answers = session["answers"] if session else {}
    
    if is_custom:
        answers[str(question_id)] = f"Свой вариант: {message.text}"
    else:
        answers[str(question_id)] = message.text
    
    await db.update_user_session(message.from_user.id, question_id + 1, answers)
    await state.clear()
    await show_question(message, question_id + 1, state)

async def show_question(message: types.Message, question_id: int, state: FSMContext):
    question = get_question_by_id(question_id)
    if not question:
        await finish_survey(message, state)
        return
    
    progress = f"Вопрос {question_id} из {get_total_questions()}"
    
    if question["type"] == "choice":
        keyboard_buttons = []
        for option in question["options"]:
            keyboard_buttons.append([InlineKeyboardButton(
                text=option, 
                callback_data=f"answer_{question_id}_{option}"
            )])
        
        keyboard = InlineKeyboardMarkup(inline_keyboard=keyboard_buttons)
        if question_id == 1:
            await message.answer(f"{progress}\n\n❓ {question['text']}", reply_markup=keyboard)
        else:
            await message.edit_text(f"{progress}\n\n❓ {question['text']}", reply_markup=keyboard)
        
    elif question["type"] == "multiple":
        keyboard_buttons = []
        for option in question["options"]:
            keyboard_buttons.append([InlineKeyboardButton(
                text=f"☐ {option}", 
                callback_data=f"multi_{question_id}_{option}"
            )])
        
        keyboard_buttons.append([InlineKeyboardButton(
            text="✅ Завершить выбор", 
            callback_data=f"finish_multi_{question_id}"
        )])
        
        keyboard = InlineKeyboardMarkup(inline_keyboard=keyboard_buttons)
        if question_id == 1:
            await message.answer(f"{progress}\n\n❓ {question['text']}\n\nВыберите один или несколько вариантов:", reply_markup=keyboard)
        else:
            await message.edit_text(f"{progress}\n\n❓ {question['text']}\n\nВыберите один или несколько вариантов:", reply_markup=keyboard)
        
    elif question["type"] == "text":
        keyboard = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="Пропустить", callback_data=f"skip_{question_id}")]
        ])
        if question_id == 1:
            await message.answer(f"{progress}\n\n❓ {question['text']}\n\nВведите ваш ответ:", reply_markup=keyboard)
        else:
            await message.edit_text(f"{progress}\n\n❓ {question['text']}\n\nВведите ваш ответ:", reply_markup=keyboard)
        await state.set_state(SurveyStates.waiting_for_text)
        await state.update_data(current_question=question_id)

async def finish_survey(message: types.Message, state: FSMContext):
    session = await db.get_user_session(message.from_user.id)
    if session and session["answers"]:
        await db.save_survey(
            user_id=message.from_user.id,
            first_name=session.get("first_name", ""),
            last_name=session.get("last_name", ""),
            answers=session["answers"]
        )
    
    await db.clear_user_session(message.from_user.id)
    await state.clear()
    
    await message.answer(
        "✅ Опрос завершен!\n\n"
        "Спасибо за ваши ответы. Ваша анкета автоматически сохранена в базе данных.\n"
        "HR специалисты смогут ознакомиться с вашими ответами.\n\n"
        "⚠️ Анкету можно отправить только один раз!"
    )

@dp.message(Command("stop"))
async def stop_command(message: types.Message, state: FSMContext):
    session = await db.get_user_session(message.from_user.id)
    if session and session.get("answers") and len(session["answers"]) > 0:
        await message.answer("Вы уже прошли опрос! Анкету можно отправить только один раз.")
        return
        
    if session and session["answers"]:
        await db.save_survey(
            user_id=message.from_user.id,
            first_name=session.get("first_name", ""),
            last_name=session.get("last_name", ""),
            answers=session["answers"]
        )
        await message.answer("Опрос остановлен и сохранен. Анкету можно отправить только один раз!")
    else:
        await message.answer("Опрос остановлен. Используйте /start для начала нового опроса.")
    
    await state.clear()
    await db.clear_user_session(message.from_user.id)


async def main():
    await db.init_db()
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
