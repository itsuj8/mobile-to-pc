#!/usr/bin/env python3
import http.server
import socketserver
import os
import urllib.parse
import json
from pathlib import Path
import mimetypes

PORT = 8000
RECEIVE_FOLDER = "receive"
SENT_FOLDER = "sent"
CHUNK_SIZE = 8192  # 8KB chunks for streaming

# Create folders if they don't exist
os.makedirs(RECEIVE_FOLDER, exist_ok=True)
os.makedirs(SENT_FOLDER, exist_ok=True)

class FileServerHandler(http.server.SimpleHTTPRequestHandler):
    
    def do_GET(self):
        if self.path == '/' or self.path == '/index.html':
            self.send_response(200)
            self.send_header('Content-type', 'text/html')
            self.end_headers()
            with open('index.html', 'rb') as f:
                # Stream HTML file in chunks
                while True:
                    chunk = f.read(CHUNK_SIZE)
                    if not chunk:
                        break
                    self.wfile.write(chunk)
        
        elif self.path.startswith('/list-files'):
            # List files in the sent folder
            self.send_response(200)
            self.send_header('Content-type', 'application/json')
            self.end_headers()
            
            files = []
            if os.path.exists(SENT_FOLDER):
                for filename in os.listdir(SENT_FOLDER):
                    filepath = os.path.join(SENT_FOLDER, filename)
                    if os.path.isfile(filepath):
                        files.append({
                            'name': filename,
                            'size': os.path.getsize(filepath)
                        })
            
            self.wfile.write(json.dumps(files).encode())
        
        elif self.path.startswith('/download/'):
            # Download file from sent folder with streaming
            filename = urllib.parse.unquote(self.path[10:])
            filepath = os.path.join(SENT_FOLDER, filename)
            
            if os.path.exists(filepath) and os.path.isfile(filepath):
                file_size = os.path.getsize(filepath)
                
                self.send_response(200)
                mime_type, _ = mimetypes.guess_type(filepath)
                if mime_type:
                    self.send_header('Content-type', mime_type)
                else:
                    self.send_header('Content-type', 'application/octet-stream')
                self.send_header('Content-Disposition', f'attachment; filename="{filename}"')
                self.send_header('Content-Length', str(file_size))
                self.send_header('Accept-Ranges', 'bytes')
                self.end_headers()
                
                # Stream file in chunks to avoid memory issues
                with open(filepath, 'rb') as f:
                    while True:
                        chunk = f.read(CHUNK_SIZE)
                        if not chunk:
                            break
                        try:
                            self.wfile.write(chunk)
                        except BrokenPipeError:
                            print(f"Connection closed while downloading: {filename}")
                            break
                
                print(f"File downloaded: {filename} ({file_size} bytes)")
            else:
                self.send_error(404, 'File not found')
        
        else:
            self.send_error(404, 'Not Found')
    
    def do_POST(self):
        if self.path == '/upload':
            try:
                # Parse the form data manually
                content_type = self.headers['Content-Type']
                
                if 'multipart/form-data' not in content_type:
                    self.send_error(400, 'Bad Request')
                    return
                
                # Get boundary from content type
                boundary = None
                for part in content_type.split(';'):
                    part = part.strip()
                    if part.startswith('boundary='):
                        boundary = part.split('=', 1)[1].strip()
                        if boundary.startswith('"') and boundary.endswith('"'):
                            boundary = boundary[1:-1]
                        boundary = boundary.encode()
                        break
                
                if not boundary:
                    self.send_error(400, 'No boundary found')
                    return
                
                # Get content length
                content_length = int(self.headers['Content-Length'])
                
                print(f"Receiving upload: {content_length} bytes")
                
                # Read and parse multipart data in chunks
                remaining = content_length
                boundary_line = b'--' + boundary
                end_boundary = b'--' + boundary + b'--'
                
                # Buffer for reading
                buffer = b''
                current_file = None
                current_filename = None
                in_file_data = False
                bytes_written = 0
                
                while remaining > 0:
                    # Read chunk
                    chunk_size = min(CHUNK_SIZE, remaining)
                    chunk = self.rfile.read(chunk_size)
                    remaining -= len(chunk)
                    buffer += chunk
                    
                    # Process buffer
                    while True:
                        if not in_file_data:
                            # Look for headers
                            header_end = buffer.find(b'\r\n\r\n')
                            if header_end == -1:
                                break
                            
                            headers = buffer[:header_end].decode('utf-8', errors='ignore')
                            buffer = buffer[header_end + 4:]
                            
                            # Extract filename
                            if 'filename="' in headers:
                                filename_start = headers.find('filename="') + 10
                                filename_end = headers.find('"', filename_start)
                                current_filename = headers[filename_start:filename_end]
                                
                                if current_filename:
                                    filepath = os.path.join(RECEIVE_FOLDER, current_filename)
                                    current_file = open(filepath, 'wb')
                                    in_file_data = True
                                    bytes_written = 0
                                    print(f"Uploading: {current_filename}")
                        else:
                            # Look for boundary
                            boundary_pos = buffer.find(boundary_line)
                            
                            if boundary_pos == -1:
                                # No boundary found, write most of buffer to file
                                # Keep last 1KB in buffer in case boundary is split
                                if len(buffer) > 1024:
                                    write_data = buffer[:-1024]
                                    buffer = buffer[-1024:]
                                    
                                    if current_file:
                                        current_file.write(write_data)
                                        bytes_written += len(write_data)
                                break
                            else:
                                # Found boundary, write data before it
                                # Remove trailing \r\n before boundary
                                data_end = boundary_pos
                                if boundary_pos >= 2 and buffer[boundary_pos-2:boundary_pos] == b'\r\n':
                                    data_end -= 2
                                
                                if current_file and data_end > 0:
                                    current_file.write(buffer[:data_end])
                                    bytes_written += data_end
                                    current_file.close()
                                    print(f"Completed: {current_filename} ({bytes_written} bytes)")
                                
                                current_file = None
                                current_filename = None
                                in_file_data = False
                                
                                # Move buffer past boundary
                                buffer = buffer[boundary_pos:]
                                
                                # Check for end boundary
                                if buffer.startswith(end_boundary):
                                    buffer = b''
                                    break
                                
                                # Skip boundary line
                                newline_pos = buffer.find(b'\r\n')
                                if newline_pos != -1:
                                    buffer = buffer[newline_pos + 2:]
                
                # Close any remaining file
                if current_file:
                    if buffer:
                        # Write remaining buffer data
                        end_pos = len(buffer)
                        if buffer.endswith(b'\r\n'):
                            end_pos -= 2
                        if end_pos > 0:
                            current_file.write(buffer[:end_pos])
                    current_file.close()
                    print(f"Upload completed: {current_filename}")
                
                # Send success response
                self.send_response(200)
                self.send_header('Content-type', 'application/json')
                self.end_headers()
                self.wfile.write(json.dumps({
                    'status': 'success', 
                    'message': 'File uploaded successfully'
                }).encode())
                
            except Exception as e:
                print(f"Upload error: {str(e)}")
                import traceback
                traceback.print_exc()
                self.send_response(500)
                self.send_header('Content-type', 'application/json')
                self.end_headers()
                self.wfile.write(json.dumps({
                    'status': 'error', 
                    'message': str(e)
                }).encode())
        
        else:
            self.send_error(404, 'Not Found')

def main():
    with socketserver.TCPServer(("", PORT), FileServerHandler) as httpd:
        print(f"Server running on port {PORT}")
        print(f"Access from this PC: http://localhost:{PORT}")
        print(f"Access from mobile: http://<your-pc-ip>:{PORT}")
        print(f"\nReceive folder: {os.path.abspath(RECEIVE_FOLDER)}")
        print(f"Sent folder: {os.path.abspath(SENT_FOLDER)}")
        print(f"\nChunk size: {CHUNK_SIZE} bytes (optimized for large files)")
        print("\nPress Ctrl+C to stop the server\n")
        
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            print("\n\nServer stopped.")

if __name__ == "__main__":
    main()
