import mysql.connector
from getpass import getpass

password = getpass("Enter your SmartCampusApp password: ")

try:
    connection = mysql.connector.connect(
        host="127.0.0.1",
        user="smartcampus_app",
        password=password,
        database="smart_campus"
    )

    print("SUCCESS: MySQL database connected!")
    connection.close()

except mysql.connector.Error as error:
    print("FAILED:", error)