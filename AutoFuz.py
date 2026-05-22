# Selenium-based automatic FuzDrop submission
# https://fuzdrop.bio.unipd.it/predictor
# Please view the README file before using
import atexit
import queue
import threading
import time
import tkinter
from concurrent.futures.thread import ThreadPoolExecutor
from tkinter import Tk, Label, Spinbox, IntVar, Button, Checkbutton, StringVar
from tkinter.filedialog import askopenfilename
from tkinter.filedialog import asksaveasfilename
from tkinter.ttk import Combobox

from selenium import webdriver
from selenium.common import WebDriverException
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC

MAX_WORKERS = 5

# Make the gui
root = Tk()
root.title("AutoFuz")
root.geometry("300x400")
Label(root, text="Timeout delay: ").pack()
delay_spinbox = Spinbox(root, from_=1, to=60, textvariable=IntVar(value=10))
delay_spinbox.pack(pady=10)

input_loc = None


def set_name_csv():
    global input_loc
    input_loc = askopenfilename()
    input_file_label['text'] = input_loc[input_loc.rfind('/') + 1:]


Button(root, text="Choose Input File...", command=set_name_csv).pack(pady=10)
input_file_label = Label(root, text=str(input_loc))
input_file_label.pack()

output_loc = None


def set_output_loc():
    global output_loc
    formatted_file_types = [("All Files", "*.*")]
    for key, value in file_types.items():
        formatted_file_types.append((value, "*." + key.lower()))
    output_loc = asksaveasfilename(
        filetypes=formatted_file_types,
        defaultextension="." + file_type.get().lower()
    )
    output_file_label['text'] = output_loc[output_loc.rfind('/') + 1:]


Button(root, text="Choose Output File...", command=set_output_loc).pack(pady=10)
output_file_label = Label(root, text=str(output_loc))
output_file_label.pack()

Label(root, text="Output Type:").pack(pady=10)

file_type = StringVar(value="CSV")
file_types = {
    "CSV": "Comma Separated Values",
    "TXT": "Text Files"
}
Combobox(root, textvariable=file_type, values=list(file_types)).pack()

hide_windows = tkinter.BooleanVar()
Checkbutton(root, text="Hide windows", variable=hide_windows).pack(pady=10)

# File Writer
STOP_CODE = None
write_queue = queue.Queue()


def create_file_writer(filepath, current_file_type):
    with open(filepath, "a") as f:
        if current_file_type == "CSV":
            f.write("Uniprot,Probability\n")
        while True:
            item = write_queue.get()
            if item is STOP_CODE:
                break
            if current_file_type == "TXT":
                f.write(f"{item['uniprot_number']}: {str(item['probability'])}\n")
            elif current_file_type == "CSV":
                f.write(f"{item['uniprot_number']},{str(item['probability'])}\n")
            else:
                raise Exception(f"Invalid file type! ({file_type.get()})")
            f.flush()  # Write immediately rather than buffering
            write_queue.task_done()


thread_local = threading.local()
active_drivers = []
drivers_lock = threading.Lock()


def get_driver(headless):
    if not hasattr(thread_local, "driver"):
        options = Options()
        if headless:
            options.add_argument("--headless")
        thread_local.driver = webdriver.Chrome(options=options)
        with drivers_lock:
            active_drivers.append(thread_local.driver)
    return thread_local.driver


def shutdown_driver():
    driver = getattr(thread_local, "driver", None)
    if driver:
        driver.quit()
        with drivers_lock:
            active_drivers.remove(thread_local.driver)
        del thread_local.driver


def cleanup_all_drivers():
    with drivers_lock:
        for driver in active_drivers:
            try:
                driver.quit()
            except WebDriverException:
                pass
        active_drivers.clear()


atexit.register(cleanup_all_drivers)


def scrape_single(fasta, timeout, headless):
    driver = get_driver(headless)

    time_snapshot = time.time()
    attempt = 1
    while time.time() - time_snapshot < timeout:
        try:
            driver.get("https://fuzdrop.bio.unipd.it/predictor")
            break
        except WebDriverException:
            attempt += 1
            print(f"{driver}: Failed to get webpage\nAttempt {attempt}...")
            time.sleep(1)
    else:
        if time.time() - time_snapshot >= timeout:
            raise TimeoutError("Could not retrieve webpage!")
        elif attempt > 1:
            print("Found driver")

    textarea = WebDriverWait(driver, timeout).until(
        EC.presence_of_element_located((By.TAG_NAME, "textarea"))
    )
    textarea.clear()
    textarea.send_keys(fasta)

    button = WebDriverWait(driver, timeout).until(
        EC.element_to_be_clickable((By.XPATH, "//button[text()='Submit ']"))
    )
    driver.execute_script("arguments[0].scrollIntoView(true); arguments[0].click();", button)

    uniprot_number = fasta[fasta.find('|') + 1:fasta.rfind('|')]

    probability = WebDriverWait(driver, timeout * 2).until(
        EC.presence_of_element_located((By.CLASS_NAME, "ms-3"))
    ).text[8:]

    write_queue.put({"uniprot_number": uniprot_number, "probability": probability})
    print(f"{uniprot_number}: {probability}")


def scrape_all(timeout, headless):
    global input_loc
    global output_loc

    # Get the values from the input file
    # noinspection PyTypeChecker
    with open(input_loc, "r") as file:
        values = []
        lines = file.readlines()
        last_index = None
        for i in range(len(lines)):
            if lines[i][0] == '>':
                if last_index is not None:
                    values.append("".join(lines[last_index:i]))
                last_index = i
        # Flush the last entry
        if last_index is not None:
            values.append("".join(lines[last_index:]))

    if output_loc is None:
        output_loc = "output.txt"
    if not file_type.get() == "CSV":
        with open(output_loc, "w") as file:
            # Cite FuzDrop developers
            file.write(
                "Values pulled from Fuzdrop\n"
                "https://fuzdrop.bio.unipd.it/predictor\n"
                "\n"
                "Hardenberg M, Horvath A, Ambrus V, Fuxreiter M, Vendruscolo M.\n"
                "Widespread occurrence of the droplet state of proteins in the human proteome.\n"
                "PNAS (2020);117(52):33254-33262. 10.1073/pnas.2007670117\n"
                "\n"
                "Vendruscolo M, Fuxreiter M.\n"
                "Sequence Determinants of the Aggregation of Proteins Within Condensates Generated by Liquid-liquid Phase Separation.\n"
                "J Mol Biol. (2021);167201-167212 10.1016/j.jmb.2021.167201\n"
                "\n"
                "Hatos A, Tosatto SCE, Vendruscolo M, Fuxreiter M.\n"
                "FuzDrop on AlphaFold: visualizing the sequence-dependent propensity of liquid-liquid phase separation and aggregation of proteins.\n"
                "Nucleic Acids Research (2022) 10.1093/nar/gkac386\n"
                "\n"
                "END TOKEN -> %\n"
            )
            file.flush()

    writer = threading.Thread(target=create_file_writer, args=(output_loc,file_type.get()), daemon=True)
    writer.start()

    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
        tasks = []
        for value in values:
            tasks.append({"fasta": value, "timeout": timeout, "headless": headless})

        futures = [executor.submit(scrape_single, **task) for task in tasks]
        for f in futures:
            f.result()

        executor.shutdown(True)

    cleanup_all_drivers()
    # Signal the writer to stop and wait for it to finish flushing
    write_queue.put(STOP_CODE)
    writer.join()



def scrape_if_correct():
    if input_loc is None:
        return
    scrape_all(int(delay_spinbox.get()), hide_windows.get())
    root.quit()


Button(root, text="Start", command=scrape_if_correct).pack(pady=10)

root.mainloop()
