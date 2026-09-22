import subprocess
import webbrowser

def run_django_runserver():
    try:
        subprocess.Popen(['python', 'manage.py', 'runserver'])

        # Open the browser after the server is started
        webbrowser.open('http://localhost:8000/')
    except subprocess.CalledProcessError as e:
        print(f"Error running 'runserver': {e}")
        
if __name__ == '__main__':
    run_django_runserver()