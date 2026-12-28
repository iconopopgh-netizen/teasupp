# init_db.py — инициализация БД: создание таблиц + тестовые данные
# Запуск: python init_db.py

from datetime import datetime, timedelta
from app import app, db, User, Session, Method


def init():
    with app.app_context():
        # Пересоздаём все таблицы (на первом этапе — с нуля)
        db.drop_all()
        db.create_all()

        # 3 тестовых пользователя
        users = [
            User(code='P-01', role='participant', wave='2025-весна'),
            User(code='L-01', role='leader', wave=None),
            User(code='O-01', role='operator', wave=None),
        ]
        db.session.add_all(users)

         # Тестовые методики
        methods = [
            Method(
                title='Диагностика эмоционального выгорания (адаптация)',
                tag='Психологическая диагностика',
                method_type='diagnostic',
                description='Опросник для оценки выраженности эмоционального выгорания у педагогов. Заполняется анонимно, результаты — для саморефлексии.',
                target_audience='педагоги',
                source='Опросник К. Маслач (адаптация Н. Е. Водопьяновой)',
                status='published',
            ),
            Method(
                title='Программа профилактики нарушений поведения (обзор)',
                tag='Профилактика нарушений поведения',
                method_type='prevention',
                description='Обзорная карточка: описание подходов к профилактике девиантного поведения, ключевые принципы, форматы групповой работы.',
                target_audience='обучающиеся',
                source='Методические материалы',
                status='published',
            ),
            Method(
                title='Сопровождение обучающихся с ОВЗ: план работы',
                tag='Сопровождение обучающихся с ОВЗ',
                method_type='correction',
                description='Каркас индивидуального плана сопровождения: диагностика, коррекционные занятия, консультирование педагогов и родителей, мониторинг.',
                target_audience='обучающиеся',
                source='ФГОС, методические рекомендации',
                status='published',
            ),
            Method(
                title='Консультирование педагогов: структура встречи',
                tag='Консультирование (педагоги, родители, администрация)',
                method_type='consultation',
                description='Структура консультативной встречи: запрос, уточнение, гипотеза, план действий, рефлексия.',
                target_audience='педагоги',
                source='Справочный материал',
                status='published',
            ),
            Method(
                title='Экспертиза образовательной среды: чек-лист',
                tag='Экспертиза образовательной среды',
                method_type='expertise',
                description='Чек-лист для оценки психологической безопасности образовательной среды по ключевым параметрам.',
                target_audience='администрация',
                source='Справочный материал',
                status='published',
            ),
            Method(
                title='Психологическое просвещение: примеры тем',
                tag='Психологическое просвещение',
                method_type='education',
                description='Список тем для просветительских мероприятий с педагогами и родителями.',
                target_audience='родители',
                source='Справочный материал',
                status='published',
            ),
        ]
        db.session.add_all(methods)


        # 1 тестовая сессия — через 3 дня
        s = Session(
            type='supervision',
            title='Супервизия: сопровождение обучающихся с ОВЗ',
            description='Разбор практических кейсов (обезличенных).',
            scheduled_at=datetime.utcnow() + timedelta(days=3),
            duration_min=90,
            max_participants=20,
        )
        db.session.add(s)

        db.session.commit()
        print('БД инициализирована.')
        print('Тестовые коды для входа: P-01 (участник), L-01 (ведущий), O-01 (оператор).')


if __name__ == '__main__':
    init()