# Selenium-based automatic FuzDrop submission
# https://fuzdrop.bio.unipd.it/predictor
# Please view the README file before using
import atexit
import os
import queue
import shutil
import sys
import tempfile
import threading
import tkinter
import webbrowser
from concurrent.futures.thread import ThreadPoolExecutor
from tkinter import Tk, Label, Spinbox, IntVar, Button, Checkbutton, StringVar, BooleanVar
from tkinter.filedialog import askopenfilename
from tkinter.filedialog import asksaveasfilename
from tkinter.ttk import Combobox

import pandas as pd
from selenium import webdriver
from selenium.common import WebDriverException
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait
from watchdog.events import FileSystemEventHandler
from watchdog.observers import Observer

MAX_WORKERS = 5
global_tmp_dir = tempfile.TemporaryDirectory(prefix="autofuz-")

class TextRedirector:
    def __init__(self, widget, tag="stdout"):
        self.widget = widget
        self.tag = tag

    def write(self, text):
        self.widget.after(0, self._write, text)

    def _write(self, text):
        self.widget.configure(state="normal")
        self.widget.insert("end", text, (self.tag,))
        self.widget.see("end")
        self.widget.configure(state="disabled")

    def flush(self):
        pass

# Make the gui
root = Tk()
root.title("AutoFuz")
root.geometry("1100x400")

left_frame = tkinter.Frame(root)
left_frame.grid(row=0, column=0, sticky="ns", padx=5, pady=5)

Label(left_frame, text="Timeout delay: ").grid(row=0, column=0)
delay_spinbox = Spinbox(left_frame, from_=1, to=60, textvariable=IntVar(value=10))
delay_spinbox.grid(row=1, column=0, pady=10)

input_loc = None


def set_name_csv():
    global input_loc
    input_loc = askopenfilename()
    input_file_label['text'] = input_loc[input_loc.rfind('/') + 1:]


Button(left_frame, text="Choose Input File...", command=set_name_csv).grid(row=2, column=0, pady=10)
input_file_label = Label(left_frame, text=str(input_loc))
input_file_label.grid(row=3, column=0)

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


Button(left_frame, text="Choose Output File...", command=set_output_loc).grid(row=4, column=0, pady=10)
output_file_label = Label(left_frame, text=str(output_loc))
output_file_label.grid(row=5, column=0)

Label(left_frame, text="Output Type:").grid(row=6, column=0, pady=10)

file_type = StringVar(value="CSV")
file_types = {
    "CSV": "Comma Separated Values",
    "TXT": "Text Files"
}
Combobox(left_frame, textvariable=file_type, values=list(file_types)).grid(row=7, column=0)

hide_windows = tkinter.BooleanVar(value=True)
Checkbutton(left_frame, text="Hide windows", variable=hide_windows).grid(row=8, column=0, pady=10)

should_get_full = BooleanVar(value=False)
Checkbutton(left_frame, text="Pull DPRs", variable=should_get_full).grid(row=9, column=0, pady=10)

Button(left_frame, text="Start", command=lambda: scrape_if_correct()).grid(row=10, column=0, pady=10)

right_frame = tkinter.Frame(root)
right_frame.grid(row=0, column=1, sticky="nsew", padx=5, pady=5)
root.columnconfigure(1, weight=1)
root.rowconfigure(0, weight=1)

console = tkinter.Text(right_frame, state="disabled", bg="white", fg="black")
console.tag_configure("stdout", foreground="black")
console.tag_configure("stderr", foreground="red")
console.pack(fill="both", expand=True)

sys.stdout = TextRedirector(console, "stdout")
sys.stderr = TextRedirector(console, "stderr")

def make_hyperlink(url):
    tag = f"link-{url}"
    console.tag_configure(tag, foreground="blue", underline=True)
    console.tag_bind(tag, "<Button-1>", lambda e: webbrowser.open(url))
    console.tag_bind(tag, "<Enter>", lambda e: console.configure(cursor="hand2"))
    console.tag_bind(tag, "<Leave>", lambda e: console.configure(cursor=""))
    return tag

def print_link(text, file):
    # noinspection PyUnresolvedReferences
    url = "file:///" + file.replace("\\", "/")
    tag = make_hyperlink(url)
    console.after(0, _write_link, text, tag)


def _write_link(text, tag):
    console.configure(state="normal")
    console.insert("end", text, (tag,))
    console.see("end")
    console.configure(state="disabled")

# File Writer
STOP_CODE = None
write_queue = queue.Queue()


def create_file_writer(filepath, current_file_type):
    with open(filepath, "w") as f:
        if current_file_type == "CSV":
            if should_get_full.get():
                f.write("uniprot,probability,num_dprs,dpr_sum,dprs\n")
            else:
                f.write("uniprot,probability\n")
        elif current_file_type == "TXT":
            # Cite FuzDrop developers
            f.write(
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
                "\n\n"
            )
        f.flush()
        while True:
            item = write_queue.get()
            if item is STOP_CODE:
                break
            # Prepare data
            uni_num = item['uniprot_number']
            prob = str(item['probability'])
            if should_get_full.get():
                dpr_num = str(item['num_dprs'])
                dpr_sum = str(item['dpr_sum'])
                dpr_ranges = "|".join([f"{start}-{end}" for start, end in item['dpr_ranges']])

            if current_file_type == "TXT":
                if should_get_full.get():
                    f.write(f"{uni_num}: {prob}, {dpr_num}, {dpr_sum}, {dpr_ranges}")
                else:
                    f.write(f"{uni_num}: {prob}")
            elif current_file_type == "CSV":
                if should_get_full.get():
                    f.write(f"{uni_num},{prob},{dpr_num},{dpr_sum},{dpr_ranges}")
                else:
                    f.write(f"{uni_num},{prob}")
            else:
                raise Exception(f"Invalid file type! ({file_type.get()})")
            f.write('\n')

            f.flush()  # Write immediately rather than buffering
            write_queue.task_done()


thread_local = threading.local()
active_drivers = []
drivers_lock = threading.Lock()

class TrackingFastaConsumer:
    def __init__(self, fasta_file, directory):
        self.fasta_copy = shutil.copyfile(fasta_file, tempfile.mktemp(dir=directory.name))
        self.fasta_file = fasta_file
        self.table = {}
        self.in_progress = {}
        self.table_lock = threading.Lock()
        self.completed = 0

    def gen_table(self):
        with open(self.fasta_copy, "r") as f:
            start = 0
            lines = f.readlines()
            for i in range(1, len(lines)):
                if lines[i][0] == '>':
                    self.table[(start, i - 1)] = lines[start:i]
                    start = i
            self.table[(start, len(lines) - 1)] = lines[start:]

    def get_fasta(self):
        with self.table_lock:
            if not self.table:
                raise IndexError("No fastas remaining in table")
            key, lines = next(iter(self.table.items()))
            self.in_progress[key] = lines
            del self.table[key]
        thread_local.fasta = "".join(lines)
        return thread_local.fasta, key

    def confirm_done(self, key):
        with self.table_lock:
            if key not in self.in_progress:
                raise KeyError(f"Key {key} not found in in_progress")
            start, end = key
            with open(self.fasta_copy, "r") as f:
                lines = f.readlines()
                new_lines = lines[0:start] + ['\n' for _ in range(start, end + 1)] + lines[end + 1:]
            with open(self.fasta_copy, "w") as f:
                f.writelines(new_lines)
            del self.in_progress[key]
            self.completed += 1

    def requeue(self, key):
        with self.table_lock:
            if key not in self.in_progress:
                raise KeyError(f"Key {key} not found in in_progress")
            self.table[key] = self.in_progress.pop(key)

    def pending_count(self):
        with self.table_lock:
            return len(self.table) + len(self.in_progress)

    def is_complete(self):
        with self.table_lock:
            return len(self.table) == 0 and len(self.in_progress) == 0


# noinspection PyTypeChecker
fasta_consumer: TrackingFastaConsumer = None

def get_driver(headless, setup_download):
    if not hasattr(thread_local, "driver"):
        options = Options()
        if headless:
            options.add_argument("--headless")
        if setup_download:
            # Setup download dir
            # noinspection PyUnresolvedReferences
            thread_local.this_tmp_dir = tempfile.TemporaryDirectory(dir=global_tmp_dir.name,suffix=str(threading.get_ident()), delete=False)
            # Enable downloads
            prefs = {
                "download.default_directory": thread_local.this_tmp_dir.name,
                "download.prompt_for_download": False,
                "download.directory_upgrade": True,
                "plugins.always_open_pdf_externally": True  # Download PDFs instead of opening them
            }
            options.add_experimental_option("prefs", prefs)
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

def wait_for_download(download_dir, filename, timeout):
    """Blocks until the file exists and no .crdownload files remain."""
    target = os.path.join(download_dir, filename)
    done = threading.Event()

    class DownloadHandler(FileSystemEventHandler):
        def on_moved(self, event):
            if event.dest_path == target:
                done.set()

        def on_created(self, event):
            if event.src_path == target:
                done.set()

    observer = Observer()
    observer.schedule(DownloadHandler(), download_dir, recursive=False)
    observer.start()

    try:
        if os.path.exists(target):
            return
        if not done.wait(timeout=timeout):
            raise TimeoutError(f"Download timed out: {filename}")
    finally:
        observer.stop()
        observer.join()

def scrape_single(fasta, key, timeout, headless, download_full):
    try:
        driver = get_driver(headless, download_full)

        driver.get("https://fuzdrop.bio.unipd.it/predictor")

        textarea = WebDriverWait(driver, timeout).until(
            EC.presence_of_element_located((By.TAG_NAME, "textarea"))
        )
        textarea.clear()
        textarea.send_keys(fasta)

        button = WebDriverWait(driver, timeout).until(
            EC.element_to_be_clickable((By.XPATH, "//button[text()='Submit ']"))
        )
        driver.execute_script("arguments[0].scrollIntoView(true); arguments[0].click();", button)

        data = {"uniprot_number": fasta[fasta.find('|') + 1:fasta.rfind('|')]}

        probability = WebDriverWait(driver, timeout * 2).until(
            EC.presence_of_element_located((By.CLASS_NAME, "ms-3"))
        ).text[8:]
        data["probability"] = probability

        if download_full:
            # Download the file
            driver.execute_script("arguments[0].scrollIntoView(true); arguments[0].click();",
                                  driver.find_element(By.XPATH, "//button[contains(text(), 'Download')]"))
            predicted_download = WebDriverWait(driver, timeout).until(
                EC.element_to_be_clickable((By.XPATH, "//span[contains(text(), 'Predicted regions')]"))
            )
            driver.execute_script("arguments[0].scrollIntoView(true); arguments[0].click();", predicted_download)

            # Read the file
            file_location = os.path.join(getattr(thread_local, 'this_tmp_dir').name, "FuzDrop - predicted regions.tsv")
            wait_for_download(
                getattr(thread_local, 'this_tmp_dir').name,
                "FuzDrop - predicted regions.tsv",
                timeout
            )
            file_contents_df = pd.read_csv(file_location, sep='\t')
            data['dpr_ranges'] = []
            data['dpr_sum'] = 0

            def filter_ranges(row):
                if row['type'] == "Droplet-promoting region":
                    data['dpr_ranges'].append((row['start'], row['end']))
                    data['dpr_sum'] += int(row['end']) - int(row['start'])

            file_contents_df.apply(filter_ranges, axis=1)
            data['num_dprs'] = len(data['dpr_ranges'])

            # Clear file for next
            os.remove(file_location)

        write_queue.put(data)
        print(f"Found: {data}")
        fasta_consumer.confirm_done(key)
    except Exception as e:
        fasta_consumer.requeue(key)
        raise e

def scrape_all(timeout, headless, download):
    print("***Starting to scrape...***")

    global input_loc
    global output_loc
    global fasta_consumer

    fasta_consumer = TrackingFastaConsumer(input_loc, global_tmp_dir)
    fasta_consumer.gen_table()

    if output_loc is None:
        output_loc = "output.txt"

    writer = threading.Thread(target=create_file_writer, args=(output_loc,file_type.get()), daemon=True)
    writer.start()

    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
        tasks = []
        for i in range(len(fasta_consumer.table)):
            fasta, key = fasta_consumer.get_fasta()
            tasks.append({"fasta": fasta, "key": key, "timeout": timeout, "headless": headless, "download_full": download})

        futures = [executor.submit(scrape_single, **task) for task in tasks]
        for f in futures:
            try:
                f.result()
            except Exception as e:
                # Cancel all other futures
                for future in futures:
                    future.cancel()

                # Move file out of temp
                new_loc = shutil.copyfile(fasta_consumer.fasta_copy, os.path.join(os.getcwd(),
                                                                                  f"{str(input_loc)[:str(input_loc).rfind('.')]}-incomplete{str(input_loc)[str(input_loc).rfind('.'):]}"))

                # Delete all empty newlines
                with open(new_loc, "r") as file:
                    lines = file.readlines()
                    new_lines = []
                    for line in lines:
                        if line != '\n':
                            new_lines.append(line)
                with open(new_loc, "w") as file:
                    file.writelines(new_lines)

                if fasta_consumer.completed > 0:
                    print("The program failed to catch everything but it still got some values!")
                    print("Check the output file to see what it captured.")
                    console.after(0, lambda: (
                        print("If it captured anything, you can rerun the program with ", end=""),
                        print_link("this", new_loc),
                        print(" auto-generated incomplete FASTA file to get the values it failed to capture!\n")
                    ))
                raise e

        executor.shutdown(True)

    cleanup_all_drivers()
    # Signal the writer to stop and wait for it to finish flushing
    write_queue.put(STOP_CODE)
    writer.join()
    print("\n*** Finished scraping!***")
    print_link("View the results\n\n", output_loc)
    os.remove(fasta_consumer.fasta_copy)



def scrape_if_correct():
    if input_loc is None:
        print("Input file is not set!", file=sys.stderr)
        return
    threading.Thread(target=lambda: scrape_all(int(delay_spinbox.get()), hide_windows.get(), should_get_full.get()), daemon=True).start()


root.mainloop()