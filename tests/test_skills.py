import unittest

from agent_app.skills import BUILTIN_SKILLS


class SkillTests(unittest.TestCase):
    def test_calculator(self) -> None:
        calculator = next(skill for skill in BUILTIN_SKILLS if skill.name == "calculator")
        self.assertEqual(calculator.run("calculate 2 * (3 + 4)"), "2 * (3 + 4) = 14")

    def test_calculator_rejects_code(self) -> None:
        calculator = next(skill for skill in BUILTIN_SKILLS if skill.name == "calculator")
        with self.assertRaises(ValueError):
            calculator.run("calculate __import__('os').system('echo bad')")


if __name__ == "__main__":
    unittest.main()
