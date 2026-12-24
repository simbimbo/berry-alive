"""Berry pop: tap the berries before they fall. A small example to start from Berry Alive, and to change."""
import random
import tkinter as tk

root = tk.Tk()
root.title('Berry pop')
wide, tall = root.winfo_screenwidth(), root.winfo_screenheight() - 48
sky = tk.Canvas(root, width=wide, height=tall, bg='#1a0f24', highlightthickness=0)
sky.pack(fill='both', expand=True)
score, missed, berries = 0, 0, {}
label = sky.create_text(20, 16, anchor='nw', fill='#f8f1ff', font=('DejaVu Sans', 20, 'bold'))


def show(): sky.itemconfig(label, text=f'Popped {score}    Missed {missed}')


def new_berry():
    size, x = random.randint(28, 48), random.randint(60, max(61, sky.winfo_width() - 60))
    berries[sky.create_oval(x - size, -2 * size, x + size, 0, fill=random.choice(['#ff6b9d', '#e3b04b', '#9a7bea', '#5fe0a0']), width=0)] = random.uniform(2, 5)
    root.after(700, new_berry)


def fall():
    global missed
    for berry, speed in list(berries.items()):
        sky.move(berry, 0, speed)
        if sky.coords(berry)[1] > sky.winfo_height():
            sky.delete(berry)
            del berries[berry]
            missed += 1
            show()
    root.after(25, fall)


def tap(event):
    global score
    for berry in reversed(list(berries)):
        a, b, c, d = sky.coords(berry)
        if a - 10 < event.x < c + 10 and b - 10 < event.y < d + 10:
            sky.delete(berry)
            del berries[berry]
            score += 1
            return show()


sky.bind('<ButtonPress-1>', tap)
show()
new_berry()
fall()
root.mainloop()
